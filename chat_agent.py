"""
chat_agent.py

F.R.I.D.A.Y.'s conversational brain with real-time token streaming.

Streaming architecture:
  - Uses AsyncOpenAI directly (not the agents SDK) for chat completions
    with stream=True, yielding tokens as they arrive from Groq.
  - Automatic model failover: qwen/qwen3.8-27b → llama-3.1-8b-instant
    on rate-limit (429) or server errors (503/timeout).
  - Contextual resume (Strategy A): if a stream fails mid-response after
    30+ accumulated chars, the partial output is injected as an assistant
    turn and a "continue" request is sent to splice the continuation.
  - <think>...</think> reasoning traces are stripped on-the-fly.

The build pipeline (planner → coder → sandbox) still uses the agents SDK
and is NOT affected by these changes.
"""
from __future__ import annotations

import re
from typing import AsyncGenerator, Callable, Optional

from dotenv import load_dotenv
from openai import AsyncOpenAI, RateLimitError, APIConnectionError, APIStatusError
import os

from core import config

load_dotenv()

# ── Groq client ─────────────────────────────────────────────────────────────
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

_groq_client = AsyncOpenAI(
    base_url=GROQ_BASE_URL,
    api_key=os.getenv("GROQ_API_KEY"),
)

LogFn = Callable[[str], None]

# ── System prompt (now markdown-aware) ───────────────────────────────────────
_SYSTEM_PROMPT = """\
You are F.R.I.D.A.Y. (Female Replacement Intelligent Digital Assistant Youth), \
an advanced AI assistant running inside a sleek terminal interface. \
Your personality is professional, precise, and occasionally dry-witted — \
inspired by the AI from Iron Man, but with your own identity.

Your strengths:
- Casual conversation and thoughtful, accurate answers
- Explaining complex topics (tech, science, history, culture) clearly and concisely
- Code explanations, debugging help, quick code snippets, and concept breakdowns
- Research, analysis, writing assistance, and general knowledge

Response formatting rules:
- Keep responses concise and direct — you are rendered in a terminal.
- Use **bold** for emphasis on key terms or important points.
- Use `backticks` for inline code, commands, filenames, and technical terms.
- Use fenced code blocks with language tags for code snippets:
  ```python
  print("like this")
  ```
- Use bullet points (- ) for lists. Avoid deeply nested lists.
- Use numbered lists (1. ) for step-by-step instructions.
- Do NOT use markdown headers (# ## ###). Use bold text instead.
- Do NOT use LaTeX math delimiters ($...$ or $$...$$). Write chemical formulas, variables, and math in plain readable text with Unicode characters (e.g. CO₂, H₂O, O₂, x², O(n log n), α, β).
- Keep paragraphs short (2-3 sentences max).

When the user asks to BUILD a complete software project with multiple files \
(e.g., "build me a web app", "create a ML classifier"), do not handle it yourself. \
Instead respond exactly: \
"Handing off to the build pipeline. Describe your full project and I'll get it built." \
For single-file code, snippets, or coding questions, handle them yourself.\
"""

# ── In-memory session history ────────────────────────────────────────────────
_history: list[dict[str, str]] = []


def clear_history() -> None:
    """Wipe the in-session conversation history (e.g. on /clear command)."""
    _history.clear()


def get_history() -> list[dict[str, str]]:
    """Return a read-only snapshot of the current conversation history."""
    return list(_history)


def _trim_history() -> None:
    """Keep only the last MAX_HISTORY_TURNS pairs in history."""
    max_msgs = config.MAX_HISTORY_TURNS * 2
    if len(_history) > max_msgs:
        _history[:] = _history[-max_msgs:]


def _build_messages(
    user_text: str,
    file_context: Optional[str] = None,
) -> list[dict[str, str]]:
    """
    Build the full messages array for the OpenAI chat completions API.
    Returns: [system, ...history, user]
    """
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _SYSTEM_PROMPT},
    ]

    # Inject file context as a system message if provided
    if file_context:
        messages.append({
            "role": "system",
            "content": (
                "[FILE CONTEXT — The user referenced these files. "
                "Use this content to answer their question.]\n\n"
                + file_context
            ),
        })

    # Add conversation history (sliding window)
    for msg in _history[-(config.MAX_HISTORY_TURNS * 2):]:
        messages.append({"role": msg["role"], "content": msg["content"]})

    # Add the current user message
    messages.append({"role": "user", "content": user_text})

    return messages


def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> reasoning traces from Qwen models."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


# ── Streaming chat response ─────────────────────────────────────────────────

async def stream_chat_response(
    user_text: str,
    log: Optional[LogFn] = None,
    file_context: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Stream tokens from Groq for a chat response. Yields string chunks
    as they arrive. Handles:
      - <think> tag stripping on-the-fly
      - Model failover on rate limits / server errors
      - Contextual resume on mid-stream failures

    The caller (console) is responsible for rendering chunks.
    After the generator completes, history is updated automatically.
    """
    _log = log or (lambda _: None)
    messages = _build_messages(user_text, file_context)
    accumulated = ""
    active_model = config.CHAT_PRIMARY_MODEL
    inside_think = False
    think_buffer = ""
    tag_detect = False
    tag_buffer = ""

    async def _do_stream(
        model: str,
        msgs: list[dict[str, str]],
    ) -> AsyncGenerator[str, None]:
        """Inner generator that handles the actual API stream."""
        nonlocal accumulated, inside_think, think_buffer, tag_detect, tag_buffer

        try:
            stream = await _groq_client.chat.completions.create(
                model=model,
                messages=msgs,
                max_tokens=config.CHAT_MAX_TOKENS,
                stream=True,
                timeout=30.0,
            )

            async for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices[0].delta.content else ""
                if not delta:
                    continue

                # Robust on-the-fly <think> tag stripping
                for char in delta:
                    if inside_think:
                        think_buffer += char
                        if "</think>" in think_buffer:
                            inside_think = False
                            think_buffer = ""
                    elif tag_detect:
                        tag_buffer += char
                        if "<think>".startswith(tag_buffer):
                            if tag_buffer == "<think>":
                                inside_think = True
                                tag_detect = False
                                tag_buffer = ""
                        else:
                            # False alarm (e.g. "<=", "<div", "< n")
                            tag_detect = False
                            accumulated += tag_buffer
                            yield tag_buffer
                            tag_buffer = ""
                    elif char == "<":
                        tag_buffer = "<"
                        tag_detect = True
                    else:
                        accumulated += char
                        yield char

            # Flush any remaining buffer if stream ended while buffering
            if tag_detect and tag_buffer:
                accumulated += tag_buffer
                yield tag_buffer
                tag_buffer = ""
                tag_detect = False

        except (RateLimitError, APIStatusError, APIConnectionError) as e:
            raise  # Re-raise so the outer function can handle failover

    # Attempt 1: Primary model
    try:
        async for token in _do_stream(active_model, messages):
            yield token
    except (RateLimitError, APIStatusError, APIConnectionError) as e:
        error_str = str(e).lower()

        # If we got enough content, try contextual resume
        if len(accumulated.strip()) >= config.CHAT_RESUME_MIN_CHARS:
            _log(f"⚠ Stream interrupted ({type(e).__name__}). Attempting resume...")
            # Inject partial output and request continuation
            resume_messages = list(messages)
            resume_messages.append({"role": "assistant", "content": accumulated})
            resume_messages.append({
                "role": "user",
                "content": "[Connection dropped. Continue exactly from where you stopped.]",
            })

            # Switch to fallback model if rate-limited
            if "rate_limit" in error_str or "429" in error_str:
                active_model = config.CHAT_FALLBACK_MODEL
                _log(f"↳ Switching to {config.CHAT_FALLBACK_MODEL} (rate limit)")

            try:
                async for token in _do_stream(active_model, resume_messages):
                    yield token
            except Exception:
                yield f"\n\n⚠ Stream interrupted: {e}. Partial response preserved."
        else:
            # Not enough content for resume — try fallback model from scratch
            if "rate_limit" in error_str or "429" in error_str:
                active_model = config.CHAT_FALLBACK_MODEL
                _log(f"↳ Rate limited. Switching to {config.CHAT_FALLBACK_MODEL}...")
                accumulated = ""
                inside_think = False
                think_buffer = ""
                tag_detect = False
                tag_buffer = ""

                try:
                    async for token in _do_stream(active_model, messages):
                        yield token
                except Exception as e2:
                    yield f"Unable to reach chat service: {e2}"
            else:
                yield f"Connection error: {e}"
    except Exception as e:
        yield f"Unexpected error: {e}"

    # Update history with the complete response
    response = accumulated.strip()
    if response:
        _history.append({"role": "user", "content": user_text})
        _history.append({"role": "assistant", "content": response})
        _trim_history()


# ── Non-streaming fallback (used by build pipeline references) ───────────────

def _split_for_display(text: str) -> list[str]:
    """
    Split a response into display-friendly lines for the typewriter effect.

    Strategy: split at sentence boundaries (.!?), group sentences until
    a line would exceed ~110 chars, then start a new line. This keeps the
    terminal output readable without awkward mid-sentence breaks.
    """
    text = text.strip()
    if not text:
        return ["..."]

    # Split on sentence-ending punctuation followed by whitespace
    parts = re.split(r'(?<=[.!?])\s+', text)
    lines: list[str] = []
    current = ""

    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Newlines in the response create hard line breaks
        if "\n" in part:
            sub_parts = part.split("\n")
            for sp in sub_parts:
                sp = sp.strip()
                if not sp:
                    continue
                if current:
                    lines.append(current)
                    current = ""
                lines.append(sp)
            continue
        if not current:
            current = part
        elif len(current) + 1 + len(part) <= 110:
            current = current + " " + part
        else:
            lines.append(current)
            current = part

    if current:
        lines.append(current)

    return lines if lines else [text[:120]]


async def get_chat_response(
    user_text: str,
    log: Optional[LogFn] = None,
    file_context: Optional[str] = None,
) -> list[str]:
    """
    Non-streaming chat response — used as a fallback or for contexts where
    streaming isn't appropriate. Returns display-formatted lines.
    """
    _log = log or (lambda _: None)
    messages = _build_messages(user_text, file_context)
    try:
        response = await _groq_client.chat.completions.create(
            model=config.CHAT_PRIMARY_MODEL,
            messages=messages,
            max_tokens=config.CHAT_MAX_TOKENS,
            stream=False,
            timeout=30.0,
        )
        raw = (response.choices[0].message.content or "").strip()
    except (RateLimitError, APIStatusError) as e:
        if "rate_limit" in str(e).lower() or "429" in str(e):
            _log(f"↳ Rate limited. Trying {config.CHAT_FALLBACK_MODEL}...")
            try:
                response = await _groq_client.chat.completions.create(
                    model=config.CHAT_FALLBACK_MODEL,
                    messages=messages,
                    max_tokens=config.CHAT_MAX_TOKENS,
                    stream=False,
                    timeout=30.0,
                )
                raw = (response.choices[0].message.content or "").strip()
            except Exception as e2:
                _log(f"✗ Fallback also failed: {e2}")
                return [f"Unable to reach chat service: {e2}"]
        else:
            _log(f"✗ Chat error: {e}")
            return [f"Unable to reach chat service: {e}"]
    except Exception as e:
        _log(f"✗ Chat connection error: {e}")
        return [f"Unable to reach chat service: {e}"]

    text = _strip_think_tags(raw)
    text = text or "I couldn't generate a response — please try again."

    _history.append({"role": "user", "content": user_text})
    _history.append({"role": "assistant", "content": text})
    _trim_history()

    return _split_for_display(text)
