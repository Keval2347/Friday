"""
ui/console.py

The bottom-left [ TERMINAL CONSOLE ] log and the bottom-right
[ SHORTCUTS ] reference panel.

Visual design:
  - Each message type has its own distinct color role (see theme.py).
  - USER and FRIDAY blocks are separated by a blank spacer line so it is
    instantly obvious where one turn ends and the next begins.
  - The gutter uses a colored ▌ left-bar for USER and FRIDAY,
    giving a chat-bubble-like feel in a terminal.
  - SYSTEM messages are visually lighter (sky blue, no gutter bar) so
    they read as infrastructure noise, not conversation.

Streaming support:
  - stream_friday_start()  → writes the FRIDAY header line
  - stream_friday_chunk()  → buffers tokens, flushes complete lines
  - stream_friday_end()    → flushes remaining buffer, does rich format pass
  - stream_friday_interrupted() → preserves partial output with warning

Rich formatting:
  - Fenced code blocks (```lang ... ```) → syntax-highlighted via rich.syntax
  - Inline `code` → amber on dark background
  - **bold** → white-soft bold
  - Bullet points (- / * ) → cyan markers
  - Numbered lists (1. 2. ) → preserved with styling

Copy support: every line is mirrored to _log_plain; _last_friday holds
the last FRIDAY response for quick clipboard export (F3 / /copy).
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from rich.text import Text
from rich.syntax import Syntax
from rich.cells import cell_len
from textual import events
from textual.widgets import RichLog, Static

from core import config
from ui import theme

# Width of the label column: "F.R.I.D.A.Y." is the longest role string
_LABEL_WIDTH = len("F.R.I.D.A.Y.")

# Left-bar characters used as visual separators for each role
_BAR_USER   = "▌"   # solid left half-block — fills the left edge for USER
_BAR_FRIDAY = "▌"   # same for FRIDAY
_BAR_SYS    = "·"   # small dot — unobtrusive for system metadata

# Indent for continuation lines (3 bar + 9 timestamp + 8 label = 20)
_CONT_INDENT = " " * 17

# ── Math / LaTeX Unicode mappings ─────────────────────────────────────────

_SUB_MAP = {
    '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄',
    '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
    '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎',
    'a': 'ₐ', 'e': 'ₑ', 'h': 'ₕ', 'i': 'ᵢ', 'j': 'ⱼ',
    'k': 'ₖ', 'l': 'ₗ', 'm': 'ₘ', 'n': 'ₙ', 'o': 'ₒ',
    'p': 'ₚ', 'r': 'ᵣ', 's': 'ₛ', 't': 'ₜ', 'u': 'ᵤ',
    'v': 'ᵥ', 'x': 'ₓ'
}

_SUP_MAP = {
    '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
    '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
    '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾',
    'i': 'ⁱ', 'n': 'ⁿ', 'x': 'ˣ'
}

_LATEX_REPLACEMENTS = [
    (r'\\times', '×'),
    (r'\\cdot', '·'),
    (r'\\div', '÷'),
    (r'\\pm', '±'),
    (r'\\mp', '∓'),
    (r'\\leq?', '≤'),
    (r'\\geq?', '≥'),
    (r'\\neq?', '≠'),
    (r'\\approx', '≈'),
    (r'\\equiv', '≡'),
    (r'\\infty', '∞'),
    (r'\\to|\\rightarrow', '→'),
    (r'\\leftarrow', '←'),
    (r'\\Rightarrow', '⇒'),
    (r'\\Leftarrow', '⇐'),
    (r'\\leftrightarrow', '↔'),
    (r'\\alpha', 'α'),
    (r'\\beta', 'β'),
    (r'\\gamma', 'γ'),
    (r'\\delta', 'δ'),
    (r'\\epsilon', 'ε'),
    (r'\\theta', 'θ'),
    (r'\\lambda', 'λ'),
    (r'\\mu', 'μ'),
    (r'\\pi', 'π'),
    (r'\\sigma', 'σ'),
    (r'\\tau', 'τ'),
    (r'\\phi', 'φ'),
    (r'\\omega', 'ω'),
    (r'\\Delta', 'Δ'),
    (r'\\Omega', 'Ω'),
    (r'\\Sigma', 'Σ'),
    (r'\\sqrt\{([^}]+)\}', r'√(\1)'),
    (r'\\sqrt', '√'),
    (r'\\(?:text|mathrm|mathbf|mathit)\{([^}]+)\}', r'\1'),
    (r'\\frac\{([^}]+)\}\{([^}]+)\}', r'(\1)/(\2)'),
    (r'\\(?:log|ln|exp|sin|cos|tan)\b', lambda m: m.group(0)[1:]),
]

_MATH_INLINE_RE = re.compile(r'\$([^\$\s](?:[^\$]*?[^\$\s])?)\$')


def _format_math_expr(raw: str) -> str:
    """Convert LaTeX formulas, subscripts, superscripts into readable Unicode text."""
    res = raw.strip()
    for pat, repl in _LATEX_REPLACEMENTS:
        if callable(repl):
            res = re.sub(pat, repl, res)
        else:
            res = re.sub(pat, repl, res)

    # Subscripts: _{...} or _char
    def _sub_repl(m: re.Match) -> str:
        content = m.group(1) or m.group(2)
        return ''.join(_SUB_MAP.get(c, c) for c in content)

    res = re.sub(r'_\{([^}]+)\}|_([0-9a-zA-Z+-=()])', _sub_repl, res)

    # Superscripts: ^{...} or ^char
    def _sup_repl(m: re.Match) -> str:
        content = m.group(1) or m.group(2)
        return ''.join(_SUP_MAP.get(c, c) for c in content)

    res = re.sub(r'\^\{([^}]+)\}|\^([0-9a-zA-Z+-=()])', _sup_repl, res)

    # Clean up double backslashes or remaining stray braces
    res = res.replace('\\', '').replace('{', '').replace('}', '')
    return res


class TerminalConsole(RichLog):
    """Timestamped system/user/AI log with per-role colors, streaming, and rich formatting."""

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("wrap", True)
        kwargs.setdefault("highlight", False)
        kwargs.setdefault("markup", False)
        super().__init__(**kwargs)
        self.add_class("panel")
        self.border_title = " TERMINAL CONSOLE "
        # Plain-text mirror for clipboard export
        self._log_plain: list[str] = []
        # Last FRIDAY response for /copy and F3
        self._last_friday: list[str] = []
        # Code block tracking for clipboard and click-to-copy
        self._code_blocks: list[dict[str, Any]] = []
        # Streaming state
        self._stream_buffer: str = ""          # partial line being accumulated
        self._stream_accumulated: str = ""     # full response text so far
        self._stream_active: bool = False
        self._stream_in_code_block: bool = False
        self._stream_code_lang: str = ""
        self._stream_code_lines: list[str] = []
        self._last_render_time: float = 0.0

    def clear(self) -> None:
        """Clear console logs and reset code block registry."""
        super().clear()
        self._code_blocks.clear()

    def on_click(self, event: events.Click) -> None:
        """Click anywhere on or inside a code block to copy it directly to clipboard."""
        target_line = self.scroll_offset.y + event.y
        for block in reversed(self._code_blocks):
            if block["start_line"] <= target_line <= block["end_line"]:
                try:
                    self.app.copy_to_clipboard(block["code"])
                    lang_label = f" ({block['lang']})" if block['lang'] else ""
                    self._write_system(f"✓ Copied code block #{block['index']}{lang_label} to clipboard.")
                    self.scroll_end(animate=False)
                except Exception:
                    pass
                return

    @staticmethod
    def _ts() -> str:
        return time.strftime("%H:%M:%S")

    # ── Rich formatting helpers ──────────────────────────────────────────

    @staticmethod
    def _format_inline(raw: str) -> Text:
        """
        Parse a single line for inline markdown:
          **bold**  → bold white
          *italic*  → soft grey italic
          `code`    → electric cyan on dark navy
          $formula$ → gold rendered math / chemical symbols / equations
          - bullet  → cyan bullet marker
          1. list   → cyan number marker
          # heading → stylized heading
          > quote   → blockquote with bar
        Returns a styled Rich Text object.
        """
        result = Text()

        # Check for display math block ($$...$$)
        trimmed = raw.strip()
        if trimmed.startswith("$$") and trimmed.endswith("$$") and len(trimmed) >= 4:
            math_content = trimmed[2:-2]
            result.append("  " + _format_math_expr(math_content), style=f"bold {theme.COLOR_FORMULA}")
            return result

        # Check for Markdown Headings (# Heading)
        heading_match = re.match(r'^(#{1,6})\s+(.*)$', raw)
        if heading_match:
            hashes, title = heading_match.groups()
            level = len(hashes)
            if level == 1:
                result.append("■ ", style=f"bold {theme.COLOR_TEXT_BRIGHT}")
                result.append(title, style=f"bold {theme.COLOR_TEXT_BRIGHT}")
            elif level == 2:
                result.append("◆ ", style=f"bold {theme.CYAN}")
                result.append(title, style=f"bold {theme.CYAN}")
            else:
                result.append("▸ ", style=f"bold {theme.COLOR_CODE_LANG}")
                result.append(title, style=f"bold {theme.COLOR_CODE_LANG}")
            return result

        # Check for blockquotes (> Note)
        quote_match = re.match(r'^>\s*(.*)$', raw)
        if quote_match:
            result.append("▎ ", style=theme.CYAN_DIM)
            raw = quote_match.group(1)

        # Check for bullet point or numbered list prefix
        bullet_match = re.match(r'^(\s*)([-*])\s+(.*)$', raw)
        num_match = re.match(r'^(\s*)(\d+\.)\s+(.*)$', raw)

        if bullet_match:
            indent, marker, body = bullet_match.groups()
            result.append(indent)
            result.append(" • ", style=f"bold {theme.COLOR_BULLET}")
            raw = body
        elif num_match:
            indent, number, body = num_match.groups()
            result.append(indent)
            result.append(f" {number} ", style=f"bold {theme.COLOR_BULLET}")
            raw = body

        # Parse **bold**, `code`, $math$, and *italic* inline
        i = 0
        while i < len(raw):
            # **bold**
            if raw[i:i+2] == "**":
                end = raw.find("**", i + 2)
                if end != -1:
                    result.append(raw[i+2:end], style=f"bold {theme.COLOR_BOLD}")
                    i = end + 2
                    continue

            # `inline code`
            if raw[i] == "`" and (i + 1 < len(raw)) and raw[i+1] != "`":
                end = raw.find("`", i + 1)
                if end != -1:
                    code_text = raw[i+1:end]
                    result.append(code_text, style=f"bold {theme.COLOR_INLINE_CODE} on {theme.COLOR_CODE_BG}")
                    i = end + 1
                    continue

            # $math/formula/equation/chemical formula$
            if raw[i] == "$" and (i + 1 < len(raw)):
                math_m = _MATH_INLINE_RE.match(raw[i:])
                if math_m:
                    expr = math_m.group(1)
                    formatted_expr = _format_math_expr(expr)
                    result.append(formatted_expr, style=f"bold {theme.COLOR_FORMULA}")
                    i += math_m.end()
                    continue

            # *italic* (single asterisk, not double)
            if raw[i] == "*" and (i + 1 < len(raw)) and raw[i+1] != "*":
                end = raw.find("*", i + 1)
                if end != -1 and raw[end:end+2] != "**":
                    result.append(raw[i+1:end], style=f"italic {theme.COLOR_ITALIC}")
                    i = end + 1
                    continue

            # Regular character — accumulate until next special marker
            next_special = len(raw)
            for marker in ["**", "`", "$", "*"]:
                pos = raw.find(marker, i + 1)
                if pos != -1 and pos < next_special:
                    next_special = pos
            result.append(raw[i:next_special], style=theme.GREEN_NEON)
            i = next_special

        return result

    # ── Internal writers ───────────────────────────────────────────────

    def _write_system(self, message: str) -> None:
        """Sky-blue system message — dim timestamp, no gutter bar."""
        t = self._ts()
        line = Text()
        line.append(f" {_BAR_SYS} ", style=theme.COLOR_TEXT_DIM)
        line.append(f"{t} ", style=theme.COLOR_TIMESTAMP)
        line.append("SYS  ", style=theme.COLOR_SYSTEM_LABEL)
        line.append(message, style=theme.COLOR_SYSTEM_TEXT)
        self.write(line)
        self._log_plain.append(f"{_BAR_SYS} {t} SYS  {message}")

    def _write_user_block(self, message: str) -> None:
        """Hot-pink USER block with left gutter bar + spacer above."""
        # Blank spacer to separate from whatever came before
        self.write(Text(""))
        self._log_plain.append("")

        t = self._ts()
        line = Text()
        line.append(f" {_BAR_USER} ", style=f"bold {theme.PINK_HOT}")
        line.append(f"{t} ", style=theme.COLOR_TIMESTAMP)
        line.append("YOU  ", style=f"bold {theme.PINK_DIM}")
        line.append(message, style=f"bold {theme.PINK_HOT}")
        self.write(line)
        self._log_plain.append(f"{_BAR_USER} {t} YOU  {message}")

    def _write_friday_first(self, message: str) -> None:
        """Electric-green FRIDAY first line — label + body on same line."""
        t = self._ts()
        line = Text()
        line.append(f" {_BAR_FRIDAY} ", style=f"bold {theme.GREEN_NEON}")
        line.append(f"{t} ", style=theme.COLOR_TIMESTAMP)
        line.append("FRIDAY  ", style=f"bold {theme.GREEN_DIM}")
        line.append(message, style=theme.GREEN_NEON)
        self.write(line)
        self._log_plain.append(f"{_BAR_FRIDAY} {t} FRIDAY  {message}")

    def _write_friday_first_rich(self, content: Text) -> None:
        """FRIDAY first line with pre-formatted Rich Text content."""
        t = self._ts()
        line = Text()
        line.append(f" {_BAR_FRIDAY} ", style=f"bold {theme.GREEN_NEON}")
        line.append(f"{t} ", style=theme.COLOR_TIMESTAMP)
        line.append("FRIDAY  ", style=f"bold {theme.GREEN_DIM}")
        line.append_text(content)
        self.write(line)

    def _write_friday_cont(self, message: str) -> None:
        """Continuation line — same green, indented to align with body."""
        line = Text()
        line.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
        line.append(_CONT_INDENT, style="")
        line.append(message, style=theme.GREEN_NEON)
        self.write(line)
        self._log_plain.append(f" {_BAR_FRIDAY} {_CONT_INDENT}{message}")

    def _write_friday_cont_rich(self, content: Text) -> None:
        """Continuation line with pre-formatted Rich Text content."""
        line = Text()
        line.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
        line.append(_CONT_INDENT, style="")
        line.append_text(content)
        self.write(line)

    def _write_code_block(self, code: str, lang: str) -> None:
        """Render a fenced code block with top-right [COPY] button and syntax highlighting."""
        clean_code = code.strip("\n")
        if not clean_code:
            return

        lang_tag = (lang or "text").strip().lower()
        block_idx = len(self._code_blocks) + 1

        # Use Pygments via Rich Syntax to highlight lines
        lexer = lang_tag if lang_tag else "text"
        try:
            syntax = Syntax(clean_code, lexer, theme="monokai", background_color=theme.COLOR_CODE_BLOCK_BG)
            highlighted = syntax.highlight(clean_code)
            raw_lines = highlighted.split()
        except Exception:
            raw_lines = [Text(line) for line in clean_code.split("\n")]

        # Responsive box width based on longest line (using display cell_len)
        max_line_len = max((cell_len(l.plain) for l in raw_lines), default=20)

        start_line = len(self.lines)

        # ── Header line with lang on left and [COPY] button on right ──
        left_label = f"╭─ {lang_tag} " if lang_tag != "text" else "╭─ code "
        copy_btn = "[📋 COPY]"
        right_label = f" {copy_btn} ─╮"

        used_cells = cell_len(left_label) + cell_len(right_label)
        box_width = max(used_cells + 2, min(max_line_len + 8, 92))
        fill_count = max(2, box_width - used_cells)
        target_box_width = used_cells + fill_count

        top_line = Text()
        top_line.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
        top_line.append(_CONT_INDENT)
        top_line.append("╭─ ", style=theme.COLOR_CODE_BORDER)
        top_line.append(lang_tag if lang_tag != "text" else "code", style=f"bold {theme.COLOR_CODE_LANG}")
        top_line.append(" " + "─" * fill_count + " ", style=theme.COLOR_CODE_BORDER)
        top_line.append(copy_btn, style=f"bold {theme.COLOR_CODE_COPY} on {theme.COLOR_CODE_COPY_BG}")
        top_line.append(" ─╮", style=theme.COLOR_CODE_BORDER)
        self.write(top_line)
        self._log_plain.append(f"```{lang_tag}")

        # ── Code lines ──
        for line in raw_lines:
            row = Text()
            row.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
            row.append(_CONT_INDENT)
            row.append("│ ", style=theme.COLOR_CODE_BORDER)
            row.append_text(line)
            pad = max(1, target_box_width - cell_len(line.plain) - 4)
            row.append(" " * pad)
            row.append(" │", style=theme.COLOR_CODE_BORDER)
            self.write(row)
            self._log_plain.append(f"  {line.plain}")

        # ── Bottom border + copy hint ──
        bot_line = Text()
        bot_line.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
        bot_line.append(_CONT_INDENT)
        bot_line.append("╰" + "─" * (target_box_width - 2) + "╯", style=theme.COLOR_CODE_BORDER)
        self.write(bot_line)
        self._log_plain.append("```")

        hint_line = Text()
        hint_line.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
        hint_line.append(_CONT_INDENT)
        hint_line.append("↳ Click block or press F3 to copy", style=theme.COLOR_TEXT_DIM)
        self.write(hint_line)

        end_line = len(self.lines)

        self._code_blocks.append({
            "index": block_idx,
            "code": clean_code,
            "lang": lang_tag,
            "start_line": start_line,
            "end_line": end_line,
        })

    def _write_friday_end_spacer(self) -> None:
        """Blank spacer line after a FRIDAY block."""
        self.write(Text(""))
        self._log_plain.append("")

    # ── Public API: standard writes ───────────────────────────────────

    def write_system(self, message: str) -> None:
        self._write_system(message)

    def write_user(self, message: str) -> None:
        self._write_user_block(message)

    def write_friday(self, lines: list[str]) -> None:
        """Plain (non-animated) multi-line FRIDAY output — build/slash."""
        if not lines:
            return
        self._last_friday = list(lines)
        self.stream_friday_start()
        for line in lines:
            self._flush_stream_line(line)
        self.stream_friday_end()

    async def write_friday_animated(self, lines: list[str]) -> None:
        """
        Typewriter-style animated chat output.
        Fades in lines with natural cadence and formats markdown code blocks.
        """
        if not lines:
            return
        self._last_friday = list(lines)
        self.stream_friday_start()
        for i, line in enumerate(lines):
            if i > 0:
                await asyncio.sleep(0.04)
            self._flush_stream_line(line)
        self.stream_friday_end()

    # ── Public API: streaming ─────────────────────────────────────────

    def stream_friday_start(self) -> None:
        """Begin a new streaming FRIDAY response. Writes the header line."""
        self._stream_buffer = ""
        self._stream_accumulated = ""
        self._stream_active = True
        self._stream_in_code_block = False
        self._stream_code_lang = ""
        self._stream_code_lines = []
        self._last_render_time = 0.0
        self._stream_first_line = True

        # Write a blank spacer before the FRIDAY block (same as non-streaming)
        # No — the header is written when first content arrives
        # Just mark that we're streaming

    def stream_friday_chunk(self, chunk: str) -> None:
        """
        Receive a token chunk from the streaming API.
        Buffers content and flushes complete lines to the console.
        """
        if not self._stream_active:
            return

        self._stream_accumulated += chunk
        self._stream_buffer += chunk

        # Process buffer for complete lines
        while "\n" in self._stream_buffer:
            line_end = self._stream_buffer.index("\n")
            complete_line = self._stream_buffer[:line_end]
            self._stream_buffer = self._stream_buffer[line_end + 1:]

            self._flush_stream_line(complete_line)

        # Throttled render of partial line (shows text as it arrives)
        now = time.time()
        if self._stream_buffer and (now - self._last_render_time) * 1000 > config.CHAT_STREAM_THROTTLE_MS:
            # Don't flush partial lines — wait for newline or end
            # But we can scroll to keep up
            self.scroll_end(animate=False)
            self._last_render_time = now

    def _flush_stream_line(self, line: str) -> None:
        """Process and write a complete line from the stream."""
        stripped = line.rstrip()

        # Handle code block boundaries
        if stripped.startswith("```"):
            if self._stream_in_code_block:
                # Closing fence — render the accumulated code block
                code = "\n".join(self._stream_code_lines)
                self._write_code_block(code, self._stream_code_lang)
                self._stream_in_code_block = False
                self._stream_code_lines = []
                self._stream_code_lang = ""
            else:
                # Opening fence — start accumulating code
                if self._stream_first_line:
                    self._write_friday_first("")
                    self._stream_first_line = False
                self._stream_in_code_block = True
                self._stream_code_lang = stripped[3:].strip()
                self._stream_code_lines = []
            return

        if self._stream_in_code_block:
            # Inside a code block — accumulate, don't render yet
            self._stream_code_lines.append(line)
            return

        # Regular text line — format and write
        if not stripped:
            # Empty line — just write spacer
            if not self._stream_first_line:
                self.write(Text(""))
                self._log_plain.append("")
            return

        if self._stream_first_line:
            # First content line gets the FRIDAY header
            formatted = self._format_inline(stripped)
            self._write_friday_first_rich(formatted)
            self._stream_first_line = False
        else:
            formatted = self._format_inline(stripped)
            self._write_friday_cont_rich(formatted)

        self._log_plain.append(stripped)
        self.scroll_end(animate=False)

    def stream_friday_end(self) -> None:
        """
        Finalize the streaming response. Flushes any remaining buffer,
        stores the complete response for clipboard, and writes end spacer.
        """
        if not self._stream_active:
            return

        # Flush remaining buffer
        remaining = self._stream_buffer.strip()
        if remaining:
            self._flush_stream_line(remaining)

        # If we were in a code block that never closed, flush it anyway
        if self._stream_in_code_block and self._stream_code_lines:
            code = "\n".join(self._stream_code_lines)
            self._write_code_block(code, self._stream_code_lang)
            self._stream_in_code_block = False

        # If nothing was ever written (empty response)
        if self._stream_first_line:
            self._write_friday_first("...")

        self._write_friday_end_spacer()

        # Store for clipboard
        self._last_friday = [self._stream_accumulated]
        self._stream_active = False
        self._stream_buffer = ""

    def stream_friday_interrupted(self, error: str) -> None:
        """
        Mark a stream as interrupted without clearing rendered output.
        The partial response is preserved and available via /copy.
        """
        # Flush what we have
        remaining = self._stream_buffer.strip()
        if remaining:
            self._flush_stream_line(remaining)

        if self._stream_in_code_block and self._stream_code_lines:
            code = "\n".join(self._stream_code_lines)
            self._write_code_block(code, self._stream_code_lang)

        if self._stream_first_line:
            self._write_friday_first("...")

        # Write the interruption warning
        warn = Text()
        warn.append(f" {_BAR_FRIDAY} ", style=theme.GREEN_DIM)
        warn.append(_CONT_INDENT, style="")
        warn.append(f"⚠ {error}", style=f"bold {theme.COLOR_STREAM_WARN}")
        self.write(warn)

        self._write_friday_end_spacer()

        # Store partial for clipboard
        self._last_friday = [self._stream_accumulated] if self._stream_accumulated else ["(interrupted)"]
        self._stream_active = False
        self._stream_buffer = ""

    # ── Clipboard support ─────────────────────────────────────────────

    def get_last_code_block(self) -> str | None:
        """Return the code string from the most recent code block, or None."""
        if self._code_blocks:
            return self._code_blocks[-1]["code"]
        return None

    def get_code_block(self, index: int) -> str | None:
        """Return code for a 1-indexed block number, or None."""
        for block in self._code_blocks:
            if block["index"] == index:
                return block["code"]
        return None

    def get_last_friday_text(self) -> str:
        return "\n".join(self._last_friday) if self._last_friday else ""

    def get_full_log_text(self) -> str:
        return "\n".join(self._log_plain)


class ShortcutsPanel(Static):
    """[ SHORTCUTS ] — yellow keys, grey descriptions."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.add_class("panel")
        self.border_title = " SHORTCUTS "

    def on_mount(self) -> None:
        text = Text()
        key_width = max(len(k) for k, _ in config.SHORTCUTS) + 3
        for i, (key, desc) in enumerate(config.SHORTCUTS):
            text.append(f"{key:<{key_width}}", style=f"bold {theme.COLOR_KEY}")
            text.append(desc, style=theme.COLOR_KEY_DESC)
            if i != len(config.SHORTCUTS) - 1:
                text.append("\n")
        self.update(text)
