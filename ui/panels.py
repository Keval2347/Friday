"""
ui/panels.py

The dashboard panels that flank the HUD, plus the two bottom-row
panels (console/shortcuts titles are handled in console.py / app.py).
Every panel is a bordered Static whose `border_title` sits directly
on the dashed border line, e.g. "[ SYSTEM STATUS ]", matching the
reference image's fieldset-style panel captions.
"""

from __future__ import annotations

from rich.text import Text
from textual.widgets import Static

from core import config
from ui import theme

# Real system metrics via psutil (already installed in venv)
try:
    import psutil as _psutil
    _PSUTIL_OK = True
    _psutil.cpu_percent(interval=None)  # prime the measurement
except ImportError:
    _PSUTIL_OK = False


def _get_cpu_temp() -> str:
    """Return CPU temperature as 'XX°C' or 'N/A' (Windows doesn't expose sensors)."""
    if not _PSUTIL_OK:
        return "N/A"
    try:
        temps = _psutil.sensors_temperatures()
        if not temps:
            return "N/A"
        for entries in temps.values():
            if entries:
                return f"{entries[0].current:.0f}°C"
    except (AttributeError, NotImplementedError, OSError):
        pass
    return "N/A"

def _kv_lines(rows: list[tuple[str, str]], label_width: int = 14) -> Text:
    text = Text()
    for i, (label, value) in enumerate(rows):
        text.append(f"{label:<{label_width}}", style=theme.COLOR_LABEL)
        # Special coloring for status values
        if value in ("ONLINE", "ACTIVE", "OK", "CLEAR", "SECURE"):
            val_style = f"bold {theme.COLOR_OK}"
        elif value in ("OFFLINE", "ERROR", "CRITICAL"):
            val_style = f"bold {theme.COLOR_CRITICAL}"
        else:
            val_style = theme.COLOR_VALUE
        text.append(f"{value}\n" if i != len(rows) - 1 else value, style=val_style)
    return text


def _bracket_bar(fraction: float, width: int = 11) -> str:
    """A clean horizontal progress bar using solid/empty block cells."""
    filled = max(0, min(width, round(fraction * width)))
    return "\u2588" * filled + "\u2591" * (width - filled)


class Panel(Static):
    """Generic bordered dashboard panel with a border-line title."""

    def __init__(
        self,
        title: str,
        content_fn,
        refresh_seconds: float = 2.0,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.add_class("panel")
        self.border_title = f" {title} "
        self._content_fn = content_fn
        self._refresh_seconds = refresh_seconds
        self._tick = 0

    def on_mount(self) -> None:
        self._redraw()
        if self._refresh_seconds > 0:
            self.set_interval(self._refresh_seconds, self._advance)

    def _advance(self) -> None:
        self._tick += 1
        self._redraw()

    def _redraw(self) -> None:
        self.update(self._content_fn(self._tick))


class SystemStatusPanel(Panel):
    """[ SYSTEM STATUS ] -- includes live session uptime, real CPU%, RAM%, temp."""

    def __init__(self, **kwargs) -> None:
        super().__init__("SYSTEM STATUS", self._content, refresh_seconds=2.0, **kwargs)
        self._ticks = 0

    def _advance(self) -> None:
        self._ticks += 1
        self._redraw()

    def _content(self, tick: int) -> Text:
        h, rem = divmod(self._ticks, 3600)
        m, s   = divmod(rem, 60)

        rows = []
        for label, value in config.SYSTEM_STATUS_FIELDS:
            if label == "UPTIME":
                value = f"{h:02d}:{m:02d}:{s:02d}"
            elif label == "CPU LOAD" and _PSUTIL_OK:
                value = f"{_psutil.cpu_percent(interval=None):05.1f}%"
            elif label == "MEMORY" and _PSUTIL_OK:
                value = f"{_psutil.virtual_memory().percent:05.1f}%"
            elif label == "SYSTEM TEMP":
                value = _get_cpu_temp()
            rows.append((label, value))
        return _kv_lines(rows)

