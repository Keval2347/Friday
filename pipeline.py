"""
pipeline.py

F.R.I.D.A.Y. backend orchestrator — the router between the three response paths:

  1. SLASH  (/clear, /history, /build, /help)  — handled locally, no model call
  2. CHAT   (general conversation/questions)    — llama-3.1-8b-instant via chat_agent
  3. BUILD  (multi-file project requests)       — planner → coder/sandbox pipeline

Intent is classified by keyword heuristics: @filename always → BUILD,
/command always → SLASH, project-builder phrases → BUILD, everything else → CHAT.
Users can always override with explicit /build or /chat slash commands.

Returns a tuple (reply_lines: list[str], response_type: str) so the UI layer
can choose the right display mode (typewriter for CHAT, plain for BUILD/SLASH).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

from agents import Runner

from planner_agent import planning_agent, extract_file_list
from coder_agent import build_project, sandbox_agent
from editor_agent import editor_agent

BASE_DIR = Path(__file__).resolve().parent
AT_FILE_PATTERN = re.compile(r"@([\w./\\-]+)")

LogFn = Callable[[str], None]

# Cached metadata from the last loaded @file context (for /context command)
_last_context_metadata: list[dict] = []

# ── Intent classification ────────────────────────────────────────────────────
# Phrases that strongly signal "build me a full project" rather than a chat question.
# Conservative on purpose — we default to CHAT for ambiguous inputs.
_BUILD_PHRASES: tuple[str, ...] = (
    "build me",
    "build a ",   "build an ",
    "create a project", "create an app", "create a web",
    "create a full",    "create a rest", "create an api",
    "create a backend", "create a frontend",
    "make a project",   "make an app",   "make a web",
    "make a full",      "make a rest",   "make an api",
    "make a backend",   "make a frontend",
    "i want to build",  "i need to build", "i'd like to build",
    "develop a ",  "develop an ",
    "write a complete", "write a full", "write an application",
    "scaffold a",  "scaffold an",
    "multi-file",  "full stack",  "full-stack",
    "entire application", "whole project",
)

# Words indicating an edit/rewrite action when @file is present
_EDIT_PHRASES: tuple[str, ...] = (
    "edit ", "update ", "modify ", "rewrite ", "replace ",
    "refactor ", "add to ", "delete from ", "fix bug in ", "patch ",
)

# Words that strongly indicate asking a question about a file rather than editing
_QUESTION_STARTS: tuple[str, ...] = (
    "what", "how", "why", "where", "which", "can", "could", "would",
    "is", "are", "do", "does", "explain", "review", "describe",
    "summarize", "analyze", "check", "show", "tell",
)


def classify_intent(text: str) -> str:
    """
    Return 'slash', 'build', or 'chat'.

    Precedence:
      1. Starts with '/'  → slash
      2. Build phrase     → build
      3. @filename token  → check if user asks to edit the file (build)
                            or asks a question / requests review (chat)
      4. Default          → chat
    """
    stripped = text.strip()
    if stripped.startswith("/"):
        return "slash"

    lower = stripped.lower()
    if any(phrase in lower for phrase in _BUILD_PHRASES):
        return "build"

    if AT_FILE_PATTERN.search(stripped):
        # If it's a question or explanation request, route to chat with context injection
        if stripped.endswith("?") or any(lower.startswith(q) for q in _QUESTION_STARTS):
            return "chat"
        # If it explicitly asks to edit, modify, or rewrite, route to the editor agent
        if any(phrase in lower for phrase in _EDIT_PHRASES) or lower.startswith(("edit", "update", "rewrite", "fix")):
            return "build"
        # Default for @file references without edit directives is chat (context-aware assistant)
        return "chat"

    return "chat"


# ── Slash command handler ────────────────────────────────────────────────────

async def _handle_slash(cmd: str, log: LogFn) -> list[str]:
    """Dispatch /command to the appropriate local handler."""
    global _last_context_metadata
    parts  = cmd.strip().lstrip("/").split(None, 1)
    name   = parts[0].lower() if parts else ""
    args   = parts[1].strip() if len(parts) > 1 else ""

    if name == "clear":
        _last_context_metadata = []
        from chat_agent import clear_history
        clear_history()
        return [
            "Conversation history cleared.",
            "Starting fresh — what's on your mind?",
        ]

    if name == "context":
        from context_loader import format_context_summary
        return format_context_summary(_last_context_metadata)

    if name == "history":
        from chat_agent import get_history
        hist = get_history()
        if not hist:
            return ["No conversation history in this session."]
        lines = [f"Last {min(len(hist)//2, 10)} exchange(s):"]
        for msg in hist[-20:]:
            role    = "YOU   " if msg["role"] == "user" else "FRIDAY"
            preview = msg["content"][:80].replace("\n", " ")
            if len(msg["content"]) > 80:
                preview += "..."
            lines.append(f"  [{role}] {preview}")
        return lines

    if name == "build":
        if not args:
            return ["Usage: /build <describe your project>"]
        log("→ [BUILD] Force-routed by /build command")
        return await handle_new_project(args, log)

    if name == "chat":
        if not args:
            return ["Usage: /chat <your message>"]
        log("↳ [CHAT]  Force-routed by /chat command")
        from context_loader import build_context_bundle
        file_context, metadata = build_context_bundle(args, log=log)
        if metadata:
            _last_context_metadata = metadata
        from chat_agent import get_chat_response
        return await get_chat_response(args, log=log, file_context=file_context)

    if name == "copy":
        # This is handled at the UI layer (app.py) because it needs
        # access to the console widget and the clipboard API.
        # We return a sentinel that run_prompt recognizes.
        return ["__COPY_LAST__"]

    if name in ("help", "?", "h"):
        return [
            "F.R.I.D.A.Y. slash commands:",
            "  /clear          Clear conversation history and context",
            "  /context        Show files loaded in current context",
            "  /history        Show recent conversation history",
            "  /copy           Copy last FRIDAY response to clipboard",
            "  /build <desc>   Force project-build pipeline",
            "  /chat  <msg>    Force conversational model",
            "  /help           Show this help",
            "",
            "Workspace Context Injection:",
            "  Use @filename or @dir/ in any prompt to inject code into context.",
            "  Example: '@pipeline.py what does stream_command do?'",
            "",
            "Keyboard shortcuts:",
            "  ENTER    Send prompt        CTRL+L   Clear screen",
            "  F3       Copy last response  CTRL+Q   Exit terminal",
            "  ↑ / ↓    History recall      TAB      Auto-complete (@files & commands)",
        ]

    return [
        f"Unknown command '/{name}'. Type /help for available commands.",
    ]


# ── Build-path handlers ──────────────────────────────────────────────────────

async def handle_edit(user_input: str, filename: str, log: LogFn) -> list[str]:
    path = BASE_DIR / filename
    if not path.exists():
        log(f"✗ Can't find '{filename}' in the workspace — nothing to edit.")
        return [f"Can't find '{filename}' — nothing to edit."]

    log(f"→ Reading {filename}...")
    current_code = path.read_text(encoding="utf-8")

    log(f"→ Asking the Editor agent to update {filename}...")
    prompt = f"""Current contents of {filename}:

{current_code}

Requested change: {user_input}

Rewrite the complete file with this change applied."""
    result = await Runner.run(editor_agent, prompt)
    updated_code = result.final_output

    path.write_text(updated_code, encoding="utf-8")
    log(f"✓ {filename} updated.")
    log("✓ Project complete.")
    return [f"{filename} updated successfully."]


async def handle_new_project(user_input: str, log: LogFn) -> list[str]:
    log("→ Planning the project...")
    plan_result = await Runner.run(planning_agent, user_input)
    plan_markdown = plan_result.final_output

    log("→ Extracting the file list from the plan...")
    try:
        file_list = extract_file_list(plan_markdown)
    except ValueError as e:
        log(f"✗ Couldn't make sense of the plan: {e}")
        return [f"Couldn't make sense of the plan: {e}"]
    log(f"→ Plan ready — {len(file_list)} file(s) to build.")

    log("→ Building the project (this can take a while)...")
    try:
        result = await build_project(coordinator=sandbox_agent, plan_input=plan_markdown)
    except Exception as e:
        log(f"✗ Build failed: {e}")
        return [f"Build failed: {e}"]

    log("✓ Build complete.")
    log("✓ Project complete.")
    summary = str(result.final_output).splitlines()
    return [line for line in summary if line.strip()] or ["Build complete."]


# ── Main entry point ─────────────────────────────────────────────────────────

async def stream_command(
    user_input: str,
    log: Optional[LogFn] = None,
):
    """
    Streaming entry point. Returns an async generator for chat intent,
    or None for slash/build (which should use process_command instead).

    Returns:
        AsyncGenerator[str, None] | None
    """
    global _last_context_metadata
    log = log or (lambda _msg: None)
    intent = classify_intent(user_input)

    if intent != "chat":
        return None

    # Chat intent → check for @file context injection
    from context_loader import build_context_bundle
    file_context, metadata = build_context_bundle(user_input, log=log)
    if metadata:
        _last_context_metadata = metadata

    from core import config as cfg
    log(f"↳ [CHAT]  {cfg.CHAT_PRIMARY_MODEL} · streaming")
    from chat_agent import stream_chat_response
    return stream_chat_response(user_input, log=log, file_context=file_context)


async def process_command(
    user_input: str,
    log: Optional[LogFn] = None,
) -> tuple[list[str], str]:
    """
    Route `user_input` to the appropriate handler and return
    (reply_lines, response_type) where response_type is one of:
      'chat'  — conversational response (UI shows typewriter effect)
      'build' — project pipeline output (UI shows plain)
      'slash' — local command output   (UI shows plain)
    """
    global _last_context_metadata
    log = log or (lambda _msg: None)
    intent = classify_intent(user_input)

    if intent == "slash":
        lines = await _handle_slash(user_input, log)
        return lines, "slash"

    if intent == "build":
        log("→ [BUILD] Project pipeline activated · gpt-oss-120b")
        match = AT_FILE_PATTERN.search(user_input)
        if match:
            lines = await handle_edit(user_input, match.group(1), log)
        else:
            lines = await handle_new_project(user_input, log)
        return lines, "build"

    # Default: chat (non-streaming fallback)
    from context_loader import build_context_bundle
    file_context, metadata = build_context_bundle(user_input, log=log)
    if metadata:
        _last_context_metadata = metadata

    from core import config as cfg
    log(f"↳ [CHAT]  {cfg.CHAT_PRIMARY_MODEL}")
    from chat_agent import get_chat_response
    lines = await get_chat_response(user_input, log=log, file_context=file_context)
    return lines, "chat"

