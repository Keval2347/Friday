"""
core/config.py

Static identity/version constants, layout thresholds, and feature
configuration for the F.R.I.D.A.Y. terminal.  Nothing here touches
a network, a database, or an AI API -- it's display data only.
"""

APP_NAME = "F.R.I.D.A.Y."
APP_FULL_NAME = "F.R.I.D.A.Y. TERMINAL"
VERSION = "v0.3.0"

AI_CORE_STATUS = "ONLINE"
SYSTEM_STATUS = "ONLINE"
TERMINAL_MODE = "INTERACTIVE"

# -- [ SYSTEM STATUS ] -------------------------------------------------
# CPU LOAD and MEMORY are overridden at runtime by psutil in panels.py.
# SYSTEM TEMP shows real sensor data or 'N/A' on Windows.
SYSTEM_STATUS_FIELDS = [
    ("AI CORE",     "ONLINE"),
    ("MEMORY",      "--.--%"),   # filled live by psutil
    ("CPU LOAD",    "--.--%"),   # filled live by psutil
    ("SYSTEM TEMP", "N/A"),      # filled live (Windows: N/A)
    ("UPTIME",      None),       # filled live by the panel (elapsed session time)
    ("TERMINAL",    "ACTIVE"),
]

# -- [ SHORTCUTS ] --------------------------------------------------------
SHORTCUTS = [
    ("ENTER", "Send Message"),
    ("CTRL+L", "Clear Screen"),
    ("CTRL+Q", "Exit Terminal"),
    ("F3", "Copy Last Response"),
    ("\u2191", "Previous Input"),
    ("\u2193", "Next Input"),
    ("TAB", "Auto Complete"),
    ("/help", "Help Menu"),
]

# Boot sequence lines played once on startup.
BOOT_SEQUENCE = [
    "SYSTEM BOOT",
    "CLEARING TERMINAL ......... OK",
    "INITIALIZING TERMINAL ..... OK",
    "HARDWARE MONITOR (CPU/RAM)  OK",
    "RENDERING ASCII HUD ....... OK",
    "TOKEN STREAMING ENGINE .... OK",
    "CONSOLE & CLIPBOARD ENGINE  OK",
    "LOADING CHAT MODEL ........ OK",
    "MULTI-AGENT BUILD PIPELINE  OK",
    "AI CORE .................... ONLINE",
    "TERMINAL READY",
]

# Layout thresholds (columns). Below the first, side panels drop.
# Below the second, the bottom console/shortcuts split stacks instead
# of sitting side by side. The reference's primary target is 120+.
WIDE_LAYOUT_WIDTH = 120
COMPACT_WIDTH_THRESHOLD = 100
MIN_HEIGHT_THRESHOLD = 30

# -- Extended responsive thresholds (auto-fit) ----------------------------
MINIMAL_WIDTH_THRESHOLD = 80    # Below: hide shortcuts panel too
NARROW_PANEL_WIDTH_THRESHOLD = 140  # Below: use slimmer side columns (24 vs 30)
TINY_HEIGHT_THRESHOLD = 25      # Below: hide the HUD entirely
SHORT_HEIGHT_THRESHOLD = 35     # Below: shrink bottom row height

# -- Chat streaming & failover -------------------------------------------
CHAT_PRIMARY_MODEL = "qwen/qwen3.8-27b"
CHAT_FALLBACK_MODEL = "llama-3.1-8b-instant"
CHAT_MAX_TOKENS = 800            # keep under Groq free-tier OTPM limit
CHAT_STREAM_THROTTLE_MS = 40     # min ms between console re-renders
CHAT_RESUME_MIN_CHARS = 30       # min accumulated chars for contextual resume

# -- File context injection -----------------------------------------------
CONTEXT_MAX_LINES = 200           # max lines to inject from a single @file
CONTEXT_MAX_FILES = 3             # max files per prompt

# -- Persistent memory ----------------------------------------------------
HISTORY_DB_PATH = "~/.friday/history.db"
MAX_HISTORY_TURNS = 10            # sliding window for prompt context
