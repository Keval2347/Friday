"""
ui/theme.py

F.R.I.D.A.Y. Multi-Spectrum Palette — dark charcoal base with a carefully curated set of vivid accent roles. Each UI element gets its own distinct hue so every component is instantly recognisable at a glance:

  Cyan     → borders, panel titles, HUD ring
  Amber    → system-status labels & values
  Green    → FRIDAY AI response text (electric lime-green)
  Pink     → USER prompt text (hot pink / rose)
  Sky Blue → SYSTEM log messages
  Yellow   → shortcut key labels, header highlights
  Grey     → dim/muted supporting text
  Orange   → header accent, uptime, version
  Red      → error / critical alerts

Background layers use very dark charcoal-grey so ALL the vivid accents stand out clearly rather than competing with a saturated blue backdrop.
"""

# ── Backgrounds ────────────────────────────────────────────────────────
BG_DEEPEST    = "#0D0D0F"        # near-black charcoal — terminal floor
BG_APP        = "#111115"        # app chrome, 1 step up
BG_PANEL      = "#141418"        # panel fill — dark but not black
BG_PANEL_ALT  = "#1A1A20"        # slightly raised panel (unused but kept)

# ── Accent roles (each component has its own hue) ─────────────────────
CYAN          = "#00E5FF"        # borders, HUD ring, panel titles
CYAN_DIM      = "#007A8A"        # muted border / inactive element
AMBER         = "#FFB300"        # system-status labels
AMBER_DIM     = "#7A5500"        # muted system text
GREEN_NEON    = "#39FF14"        # FRIDAY AI response — electric lime
GREEN_DIM     = "#1A7A0A"        # continuation / padding text
PINK_HOT      = "#fc8eac"        # USER prompt text — flamingo pink
PINK_DIM      = "#d679a3"        # USER prefix dim
SKY           = "#56CFE1"        # SYSTEM messages — light sky blue
SKY_DIM       = "#2A6070"        # muted system lines
YELLOW_NE     = "#FFE600"        # shortcut keys, version label
ORANGE        = "#FF7B00"        # header name, uptime value
RED_ALERT     = "#FF3B3B"        # errors / critical
GREY_MID      = "#787880"        # neutral supporting text
GREY_DIM      = "#3E3E46"        # dimmest text, column separators
WHITE_SOFT    = "#E8EAF0"        # general readable body text

# ── Semantic aliases (used by all other modules) ───────────────────────
COLOR_BACKGROUND     = BG_DEEPEST
COLOR_PANEL_BG       = BG_PANEL

# Borders
COLOR_BORDER         = CYAN
COLOR_BORDER_DIM     = CYAN_DIM

# HUD
COLOR_HUD_MAIN       = CYAN
COLOR_HUD_ACCENT     = YELLOW_NE
COLOR_HUD_DIM        = CYAN_DIM

# Console roles — each gets a unique hue for instant visual separation
COLOR_SYSTEM_LABEL   = SKY_DIM           # "SYSTEM" prefix
COLOR_SYSTEM_TEXT    = SKY               # SYSTEM message body
COLOR_USER_LABEL     = PINK_DIM          # "USER" prefix
COLOR_USER_TEXT      = PINK_HOT          # user's actual typed text
COLOR_FRIDAY_LABEL   = GREEN_DIM         # "F.R.I.D.A.Y." prefix
COLOR_FRIDAY_TEXT    = GREEN_NEON        # FRIDAY's response text
COLOR_TIMESTAMP      = GREY_DIM          # [HH:MM:SS] timestamps
COLOR_SEPARATOR      = GREY_DIM          # the ">" gutter separator

# Panel content
COLOR_LABEL          = AMBER_DIM         # key labels in panels
COLOR_VALUE          = AMBER             # live values in panels
COLOR_OK             = GREEN_NEON        # online / ok status
COLOR_CRITICAL       = RED_ALERT         # errors

# Header / shortcuts
COLOR_TEXT_BRIGHT    = WHITE_SOFT        # general bright readable text
COLOR_TEXT           = GREY_MID          # general body text
COLOR_TEXT_DIM       = GREY_DIM          # muted text
COLOR_TEXT_DIMMEST   = "#282830"         # barely visible padding
COLOR_STATUS_ONLINE  = GREEN_NEON        # blinking status dot
COLOR_KEY            = YELLOW_NE         # shortcut key label
COLOR_KEY_DESC       = GREY_MID          # shortcut description

# Rich response formatting (streaming / markdown rendering)
COLOR_CODE_BG        = "#1A2234"         # background for inline code spans (deep navy pill)
COLOR_CODE_BLOCK_BG  = "#14141C"         # background for fenced code blocks
COLOR_CODE_BORDER    = CYAN              # border around code blocks (#00B4D8)
COLOR_BOLD           = WHITE_SOFT        # bold text in FRIDAY responses
COLOR_ITALIC         = "#D0D0E0"         # italic text in FRIDAY responses
COLOR_INLINE_CODE    = "#00F0FF"         # inline `code` text color (electric cyan)
COLOR_BULLET         = CYAN              # bullet point markers (- / *)
COLOR_CODE_LANG      = AMBER             # language label on code blocks (#E89A3C)
COLOR_CODE_COPY      = GREEN_NEON        # copy button text (#39FF14)
COLOR_CODE_COPY_BG   = "#1C1C28"         # copy button background
COLOR_FORMULA        = "#FFD166"         # math / formulas / equations / chemical symbols
COLOR_STREAM_WARN    = AMBER             # stream interruption warnings

APP_CSS = f"""
Screen {{
    background: {COLOR_BACKGROUND};
    color: {COLOR_TEXT};
}}

/* ── Header ──────────────────────────────────────────────────────────── */
#header {{
    height: 2;
    color: {WHITE_SOFT};
    padding: 0 1;
    background: {BG_APP};
    border-bottom: solid {CYAN_DIM};
}}

/* ── Body: sidebar + HUD, capped at 50% of screen ───────────────────── */
#body {{
    layout: horizontal;
    height: auto;
    max-height: 50%;
}}

#left_col {{
    width: 30;
    layout: vertical;
}}

#left_col.hidden {{
    display: none;
}}

#center_col {{
    width: 1fr;
    layout: vertical;
    background: {COLOR_BACKGROUND};
}}

#hud {{
    height: 1fr;
    min-height: 10;
    content-align: center middle;
    color: {CYAN};
}}

/* ── Generic panel style ─────────────────────────────────────────────── */
.panel {{
    border: round {CYAN_DIM};
    border-title-color: {CYAN};
    border-title-background: {BG_PANEL};
    border-title-align: left;
    background: {BG_PANEL};
    color: {GREY_MID};
    padding: 0 1;
    height: auto;
}}

.panel:focus-within {{
    border: round {CYAN};
}}

/* ── Bottom row: console + shortcuts, fills remaining space ──────────── */
#bottom_row {{
    layout: horizontal;
    height: 1fr;
    min-height: 10;
}}

#bottom_row.stacked {{
    layout: vertical;
}}

/* ── Console panel ───────────────────────────────────────────────────── */
#console_panel {{
    border: round {CYAN_DIM};
    border-title-color: {CYAN};
    border-title-background: {BG_PANEL};
    border-title-align: left;
    background: {BG_PANEL};
    width: 3fr;
    height: 1fr;
    padding: 0 1;
    scrollbar-color: {CYAN_DIM};
    scrollbar-color-hover: {CYAN};
    scrollbar-color-active: {YELLOW_NE};
}}

/* ── Shortcuts panel ─────────────────────────────────────────────────── */
#shortcuts_panel {{
    border: round {CYAN_DIM};
    border-title-color: {CYAN};
    border-title-background: {BG_PANEL};
    border-title-align: left;
    background: {BG_PANEL};
    width: 1fr;
    height: 1fr;
    padding: 0 1;
}}

#bottom_row.stacked #console_panel, #bottom_row.stacked #shortcuts_panel {{
    width: 1fr;
}}

/* ── Prompt bar ──────────────────────────────────────────────────────── */
#prompt_bar {{
    height: 3;
    border: round {CYAN_DIM};
    background: {BG_PANEL};
    padding: 0 1;
    layout: horizontal;
}}

#prompt_bar:focus-within {{
    border: round {PINK_HOT};
}}

#prompt_caret {{
    width: 2;
    color: {PINK_HOT};
    content-align: left middle;
    text-style: bold;
}}

#prompt_input {{
    background: {BG_PANEL};
    color: {PINK_HOT};
    border: none;
}}

#prompt_input:focus {{
    background: {BG_PANEL};
}}

/* ── Responsive tweaks ───────────────────────────────────────────────── */
#bottom_row.compact-bottom {{
    min-height: 7;
}}

#shortcuts_panel.minimal-hidden {{
    display: none;
}}

#bottom_row.minimal-shortcuts #console_panel {{
    width: 1fr;
}}

#body.tiny {{
    display: none;
}}

#header.condensed {{
    height: 2;
}}
"""
