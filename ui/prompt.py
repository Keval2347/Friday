"""
ui/prompt.py

The interactive prompt line. Typing, backspace, left/right and Enter
all come for free from Textual's Input widget; this subclass adds
Up/Down history recall and Tab auto-completion for slash commands.
"""

from __future__ import annotations

from textual import events
from textual.widgets import Input

# Slash commands available for Tab completion
_SLASH_COMMANDS = ["/clear", "/context", "/copy", "/history", "/build", "/chat", "/help"]


class PromptInput(Input):
    """Single-line prompt input with shell-style history recall and Tab completion."""

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("placeholder", "Enter your prompt here... (use @file to inject code)")
        super().__init__(**kwargs)
        self._history: list[str] = []
        self._history_index: int = 0
        self._tab_matches: list[str] = []
        self._tab_index: int = 0
        self._tab_leading: str = ""
        self._tab_trailing: str = ""

    def remember(self, text: str) -> None:
        text = text.strip()
        if text and (not self._history or self._history[-1] != text):
            self._history.append(text)
        self._history_index = len(self._history)

    def _reset_tab(self) -> None:
        """Clear Tab-cycling state when the user types something new."""
        self._tab_matches = []
        self._tab_index = 0
        self._tab_leading = ""
        self._tab_trailing = ""

    async def on_key(self, event: events.Key) -> None:
        if event.key == "up":
            if self._history:
                self._history_index = max(0, self._history_index - 1)
                self.value = self._history[self._history_index]
                self.cursor_position = len(self.value)
            event.stop()
            event.prevent_default()
            self._reset_tab()
        elif event.key == "down":
            if self._history:
                self._history_index = min(len(self._history), self._history_index + 1)
                if self._history_index < len(self._history):
                    self.value = self._history[self._history_index]
                else:
                    self.value = ""
                self.cursor_position = len(self.value)
            event.stop()
            event.prevent_default()
            self._reset_tab()
        elif event.key == "tab":
            event.stop()
            event.prevent_default()

            # If we are already cycling matches from a previous Tab press, advance to next
            if self._tab_matches:
                self._tab_index = (self._tab_index + 1) % len(self._tab_matches)
                match = self._tab_matches[self._tab_index]
                suffix = "" if match.endswith("/") else " "
                self.value = self._tab_leading + match + suffix + self._tab_trailing
                self.cursor_position = len(self._tab_leading + match + suffix)
                return

            text_before = self.value[:self.cursor_position]
            text_after = self.value[self.cursor_position:]

            # 1. Slash command completion (e.g. "/co" -> "/context ", "/copy ")
            if text_before.strip().startswith("/") and " " not in text_before.strip():
                current = text_before.strip().lower()
                matches = [cmd for cmd in _SLASH_COMMANDS if cmd.lower().startswith(current)]
                if matches:
                    self._tab_matches = matches
                    self._tab_index = 0
                    self._tab_leading = ""
                    self._tab_trailing = text_after
                    match = matches[0]
                    self.value = match + " " + text_after
                    self.cursor_position = len(match + " ")
                return

            # 2. @file / @dir completion (e.g. "@pipe" -> "@pipeline.py ", "@ui/th" -> "@ui/theme.py ")
            at_idx = text_before.rfind("@")
            if at_idx != -1:
                token = text_before[at_idx:]
                # Only complete if token doesn't contain spaces (unless quoted)
                if " " not in token or token.startswith('@"') or token.startswith("@'"):
                    try:
                        from context_loader import get_file_completions
                        matches = get_file_completions(token)
                    except Exception:
                        matches = []

                    if matches:
                        self._tab_matches = matches
                        self._tab_index = 0
                        self._tab_leading = text_before[:at_idx]
                        self._tab_trailing = text_after
                        match = matches[0]
                        suffix = "" if match.endswith("/") else " "
                        self.value = self._tab_leading + match + suffix + self._tab_trailing
                        self.cursor_position = len(self._tab_leading + match + suffix)
                        return

            # No matches found -> do nothing
        else:
            # Any other key resets the Tab-cycling state
            self._reset_tab()
        # Everything else (typing, backspace, left/right, enter) is
        # left to Input's own default handling.
