"""
ui/app.py

Assembles the F.R.I.D.A.Y. terminal layout:

    header (compact, top)
    ─────────────────────────────────────────
    [ SYSTEM STATUS ] |  F.R.I.D.A.Y. HUD  |
    ─────────────────────────────────────────
    [ TERMINAL CONSOLE              ] | [ SHORTCUTS ]
    ─────────────────────────────────────────
    > Enter your prompt here...

Decorative-only panels (CORE MODULES, DATA STREAM, DIAGNOSTICS,
SIGNAL STRENGTH, THREAT STATUS) have been removed — they showed
static hardcoded data and consumed screen space needed by the console.
"""

from __future__ import annotations

import re

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import RichLog, Static

from core import backend, config
from core.controller import PromptController
from textual import work
from ui import theme
from ui.console import ShortcutsPanel, TerminalConsole
from ui.hud import HUD
from ui.panels import (
    Panel,
    SystemStatusPanel,
)
from ui.prompt import PromptInput


class BootScreen(Screen):
    """Plays the boot sequence once, then hands off to MainScreen."""

    DEFAULT_CSS = f"""
    BootScreen {{
        align: center middle;
        background: {theme.COLOR_BACKGROUND};
    }}
    #boot_container {{
        width: 66;
        height: auto;
        border: round {theme.CYAN_DIM};
        border-title-color: {theme.CYAN};
        border-title-background: {theme.BG_PANEL};
        background: {theme.BG_PANEL};
        padding: 1 2;
    }}
    #boot_title {{
        width: 100%;
        text-align: center;
        color: {theme.CYAN};
        text-style: bold;
        margin-bottom: 1;
    }}
    #boot_log {{
        width: 100%;
        height: auto;
        background: {theme.BG_PANEL};
    }}
    #boot_skip_hint {{
        width: 100%;
        text-align: center;
        color: {theme.GREY_DIM};
        margin-top: 1;
    }}
    """

    def compose(self) -> ComposeResult:
        with Container(id="boot_container"):
            yield Static("F.R.I.D.A.Y. TERMINAL SYSTEM BOOT", id="boot_title")
            yield RichLog(id="boot_log", wrap=False, highlight=False, markup=False)
            yield Static("press any key to skip", id="boot_skip_hint")

    def on_mount(self) -> None:
        self._lines = list(config.BOOT_SEQUENCE)
        self._index = 0
        self.set_interval(0.25, self._play_next, pause=False)

    def on_key(self, event: events.Key) -> None:
        """Allow skipping the boot animation with any key."""
        self.app.switch_screen(MainScreen())

    def on_click(self) -> None:
        """Allow clicking anywhere to skip boot animation."""
        self.app.switch_screen(MainScreen())

    def _format_line(self, line_str: str) -> Text:
        t = Text()
        t.append("[ ", style=theme.CYAN_DIM)
        if line_str == "SYSTEM BOOT":
            t.append(">> ", style=theme.CYAN_DIM)
            t.append(line_str, style=f"bold {theme.CYAN}")
        elif line_str == "TERMINAL READY":
            t.append(">> ", style=theme.CYAN_DIM)
            t.append(line_str, style=f"bold {theme.YELLOW_NE}")
        elif re.search(r"\s*(?:\.{2,}|\s{2,})\s*", line_str):
            parts = re.split(r"(\s*\.{2,}\s*|\s{2,})", line_str, maxsplit=1)
            if len(parts) >= 3:
                name, sep, status = parts[0], parts[1], parts[2]
                t.append(name, style=theme.WHITE_SOFT)
                t.append(sep, style=theme.GREY_DIM)
                status_str = status.strip()
                if status_str in ("OK", "ONLINE"):
                    t.append(status_str, style=f"bold {theme.GREEN_NEON}")
                else:
                    t.append(status_str, style=f"bold {theme.CYAN}")
            else:
                t.append(line_str, style=theme.WHITE_SOFT)
        else:
            t.append(line_str, style=theme.WHITE_SOFT)
        t.append(" ]", style=theme.CYAN_DIM)
        return t

    def _play_next(self) -> None:
        log = self.query_one("#boot_log", RichLog)
        if self._index < len(self._lines):
            log.write(self._format_line(self._lines[self._index]))
            self._index += 1
        else:
            self.app.switch_screen(MainScreen())


class Header(Static):
    """Plain top status row: identity + AI core / system / mode + version."""

    def on_mount(self) -> None:
        self._ticks = 0
        self._redraw()
        self.set_interval(1.0, self._advance)

    def _advance(self) -> None:
        self._ticks += 1
        self._redraw()

    def _redraw(self) -> None:
        blink_on = self._ticks % 2 == 0
        width = self.size.width
        condensed = width < config.MINIMAL_WIDTH_THRESHOLD
        text = Text()
        # App name — orange/warm
        text.append(">> ", style=theme.GREY_DIM)
        text.append(config.APP_FULL_NAME, style=f"bold {theme.ORANGE}")
        text.append("   " if condensed else "     ")
        # AI CORE
        text.append("AI CORE: ", style=theme.GREY_MID)
        text.append(config.AI_CORE_STATUS, style=f"bold {theme.GREEN_NEON}")
        text.append("  ", style="")
        # Blink dot + SYSTEM
        text.append("\u25cf " if blink_on else "\u25cb ", style=f"bold {theme.GREEN_NEON}")
        text.append("SYS: " if condensed else "SYSTEM: ", style=theme.GREY_MID)
        text.append(config.SYSTEM_STATUS, style=f"bold {theme.CYAN}")
        if not condensed:
            text.append("   ", style="")
            text.append("MODE: ", style=theme.GREY_MID)
            text.append(config.TERMINAL_MODE, style=f"bold {theme.YELLOW_NE}")
            text.append("     ")
            text.append("v", style=theme.GREY_DIM)
            text.append(config.VERSION, style=theme.ORANGE)
        self.update(text)


class MainScreen(Screen):
    """The primary F.R.I.D.A.Y. terminal screen."""

    BINDINGS = [
        ("ctrl+l", "clear_log", "Clear log"),
        ("f3", "copy_last_response", "Copy last response"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.controller = PromptController(
            responder=backend.respond,
            streamer=backend.stream,
        )

    def compose(self) -> ComposeResult:
        yield Header(id="header")
        with Container(id="body"):
            with Vertical(id="left_col"):
                yield SystemStatusPanel(id="panel_status")
            with Vertical(id="center_col"):
                yield HUD(id="hud")
        with Horizontal(id="bottom_row"):
            yield TerminalConsole(id="console_panel")
            yield ShortcutsPanel(id="shortcuts_panel")
        with Horizontal(id="prompt_bar"):
            yield Static("> ", id="prompt_caret")
            yield PromptInput(id="prompt_input")

    def on_mount(self) -> None:
        console = self.query_one("#console_panel", TerminalConsole)
        console.write_system("F.R.I.D.A.Y. Terminal initialized successfully.")
        console.write_system("All core systems online. Streaming enabled.")
        console.write_system(f"Chat: {config.CHAT_PRIMARY_MODEL}  ·  Build: gpt-oss-120b")
        console.write_system("Type /help for commands or just start talking.")
        self.query_one("#prompt_input", PromptInput).focus()
        self._apply_responsive_layout()

    def on_resize(self, event: events.Resize) -> None:
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        width = self.size.width
        height = self.size.height

        left = self.query_one("#left_col")
        bottom_row = self.query_one("#bottom_row")
        body = self.query_one("#body")
        shortcuts = self.query_one("#shortcuts_panel")
        header = self.query_one("#header")

        # -- Width breakpoints ------------------------------------------------
        compact = width < config.COMPACT_WIDTH_THRESHOLD
        minimal = width < config.MINIMAL_WIDTH_THRESHOLD

        # Hide the left sidebar on compact terminals (HUD fills the body)
        left.set_class(compact, "hidden")

        # Stack bottom row on medium-width terminals
        bottom_row.set_class(width < config.WIDE_LAYOUT_WIDTH, "stacked")

        # Hide shortcuts panel on very narrow terminals
        shortcuts.set_class(minimal, "minimal-hidden")
        bottom_row.set_class(minimal, "minimal-shortcuts")

        # Condense header on narrow terminals
        header.set_class(minimal, "condensed")

        # -- Height breakpoints -----------------------------------------------
        tiny = height < config.TINY_HEIGHT_THRESHOLD
        short = height < config.SHORT_HEIGHT_THRESHOLD

        # Hide the HUD body when terminal is very short
        body.set_class(tiny, "tiny")

        # Shrink bottom row on short terminals
        bottom_row.set_class(short and not tiny, "compact-bottom")

    def action_clear_log(self) -> None:
        self.query_one("#console_panel", TerminalConsole).clear()

    def action_copy_last_response(self) -> None:
        """F3 key or /copy: copy last code block if present, otherwise full response."""
        console = self.query_one("#console_panel", TerminalConsole)
        code = console.get_last_code_block()
        if code:
            self.app.copy_to_clipboard(code)
            console.write_system("✓ Copied latest code block to clipboard.")
            return

        text = console.get_last_friday_text()
        if text:
            self.app.copy_to_clipboard(text)
            console.write_system("✓ Copied last response to clipboard.")
        else:
            console.write_system("Nothing to copy yet.")

    def on_input_submitted(self, event: PromptInput.Submitted) -> None:
        text = event.value.strip()
        prompt_input = self.query_one("#prompt_input", PromptInput)
        prompt_input.remember(text)
        prompt_input.value = ""
        if not text:
            return

        console = self.query_one("#console_panel", TerminalConsole)
        console.write_user(text)
        self.run_prompt(text)

    @work(exclusive=True)
    async def run_prompt(self, text: str) -> None:
        console = self.query_one("#console_panel", TerminalConsole)
        try:
            # Try streaming path first (chat intent)
            stream = await self.controller.handle_prompt_streaming(
                text, log=console.write_system
            )
            if stream is not None:
                # Streaming chat response — render tokens in real-time
                console.stream_friday_start()
                try:
                    async for chunk in stream:
                        console.stream_friday_chunk(chunk)
                    console.stream_friday_end()
                except Exception as stream_err:
                    console.stream_friday_interrupted(
                        f"Stream error: {stream_err}"
                    )
                return

            # Non-streaming path (slash / build / forced chat fallback)
            result = await self.controller.handle_prompt(text, log=console.write_system)
            if result.reply_lines:
                # Handle /copy sentinel from pipeline
                if result.reply_lines == ["__COPY_LAST__"]:
                    self.action_copy_last_response()
                    return
                if result.response_type == "chat":
                    # Typewriter effect — gives a live, conversational feel
                    await console.write_friday_animated(result.reply_lines)
                else:
                    # Build / slash output: plain display (can be long structured text)
                    console.write_friday(result.reply_lines)
        except Exception as e:
            # Last-resort safety net
            console.write_system(f"✗ Unexpected error: {e}")
            console.write_friday(["Something went wrong — check the console log above."])


class FridayApp(App):
    """F.R.I.D.A.Y. Deep Ocean AI Terminal shell (frontend only)."""

    TITLE = config.APP_NAME
    CSS = theme.APP_CSS
    BINDINGS = [
        ("ctrl+c", "quit", "Quit"),
        ("ctrl+q", "quit", "Quit"),
    ]

    def on_mount(self) -> None:
        self.push_screen(BootScreen())
