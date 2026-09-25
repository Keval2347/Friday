"""
context_loader.py

Smart file & directory context injection engine for F.R.I.D.A.Y. (v0.3.0).

Capabilities:
  - Extracts @path/to/file and @path/to/dir/ references from user prompts.
  - Formats file contents with line numbering (1 | ...) and line budgets (CONTEXT_MAX_LINES).
  - Generates lightweight ASCII tree summaries for directory references (@dir/).
  - Detects binary files safely to avoid polluting context windows.
  - Assembles structured context preambles for the LLM system prompt.
  - Provides Tab-completion candidates for @ paths in the interactive prompt.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Optional

from core import config

LogFn = Callable[[str], None]

# Directories to ignore when traversing or offering completions
IGNORED_DIRS = {
    ".git",
    ".svn",
    ".hg",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".tox",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".gemini",
    ".idea",
    ".vscode",
    "dist",
    "build",
    "friday_cli.egg-info",
    ".tempmediaStorage",
    ".user_uploaded",
}

# Known binary extensions to skip reading as text
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".bmp", ".tiff",
    ".pdf", ".zip", ".tar", ".gz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyd", ".bin",
    ".db", ".sqlite", ".sqlite3", ".woff", ".woff2", ".ttf", ".eot",
}

# Regex to capture @file or @"quoted path" tokens
# Matches @ immediately preceded by start of string or whitespace
_AT_REF_PATTERN = re.compile(r'(?:^|\s)@(?:["\']([^"\']+)["\']|([^\s]+))')


def extract_file_refs(text: str) -> list[str]:
    """
    Extract @file, @dir/, @"quoted/path" references from user input.
    Returns a deduplicated list of cleaned path strings in order of appearance.
    """
    refs: list[str] = []
    for match in _AT_REF_PATTERN.finditer(text):
        quoted, unquoted = match.groups()
        raw = quoted if quoted is not None else unquoted
        if not raw:
            continue
        # Strip trailing sentence punctuation if unquoted
        if quoted is None:
            raw = re.sub(r'[,.;:!?)"\']+$', '', raw)
        raw = raw.strip()
        if raw and raw not in refs:
            refs.append(raw)
    return refs


def resolve_path(path_str: str, base_dir: Path | str = ".") -> Path:
    """
    Resolve a user-provided path string relative to base_dir or user home.
    """
    cleaned = path_str.strip().strip('"\'')
    p = Path(os.path.expanduser(cleaned))
    if p.is_absolute():
        return p.resolve()
    base = Path(base_dir).resolve()
    return (base / p).resolve()


def _is_binary(path: Path) -> bool:
    """Check if file is binary by extension or initial byte scan."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with open(path, "rb") as f:
            chunk = f.read(2048)
            if b"\x00" in chunk:
                return True
    except Exception:
        pass
    return False


def load_file_content(
    path_str: str,
    max_lines: int = config.CONTEXT_MAX_LINES,
    base_dir: Path | str = ".",
) -> dict:
    """
    Read a file and format its content with line numbers for LLM context.
    Truncates if line count exceeds max_lines.
    """
    resolved = resolve_path(path_str, base_dir)
    display_name = path_str.replace("\\", "/")

    if not resolved.exists():
        return {
            "ref": path_str,
            "path": str(resolved),
            "name": resolved.name,
            "is_dir": False,
            "error": f"File not found: {path_str}",
            "lines": 0,
            "total_lines": 0,
            "truncated": False,
            "content": f"[Error: File '{display_name}' does not exist]",
            "size_bytes": 0,
        }

    if resolved.is_dir():
        return load_dir_content(path_str, base_dir=base_dir)

    try:
        size = resolved.stat().st_size
    except Exception:
        size = 0

    if _is_binary(resolved):
        return {
            "ref": path_str,
            "path": str(resolved),
            "name": resolved.name,
            "is_dir": False,
            "error": None,
            "lines": 0,
            "total_lines": 0,
            "truncated": False,
            "content": f"[Binary file: '{display_name}' ({size} bytes) — content not displayed]",
            "size_bytes": size,
        }

    try:
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
    except Exception as e:
        return {
            "ref": path_str,
            "path": str(resolved),
            "name": resolved.name,
            "is_dir": False,
            "error": f"Could not read {path_str}: {e}",
            "lines": 0,
            "total_lines": 0,
            "truncated": False,
            "content": f"[Error reading '{display_name}': {e}]",
            "size_bytes": size,
        }

    total_lines = len(all_lines)
    truncated = total_lines > max_lines
    slice_lines = all_lines[:max_lines]

    formatted: list[str] = []
    for idx, line in enumerate(slice_lines, 1):
        formatted.append(f"{idx:4d} | {line.rstrip()}")

    content_str = "\n".join(formatted)
    if truncated:
        content_str += (
            f"\n... [Truncated: showing first {max_lines} of {total_lines} lines. "
            f"Reference specific sections if needed.]"
        )

    return {
        "ref": path_str,
        "path": str(resolved),
        "name": resolved.name,
        "is_dir": False,
        "error": None,
        "lines": min(total_lines, max_lines),
        "total_lines": total_lines,
        "truncated": truncated,
        "content": content_str,
        "size_bytes": size,
    }


def load_dir_content(
    path_str: str,
    max_depth: int = 2,
    max_entries: int = 40,
    base_dir: Path | str = ".",
) -> dict:
    """
    Generate a concise ASCII tree representation of a directory.
    """
    resolved = resolve_path(path_str, base_dir)
    display_name = path_str.replace("\\", "/").rstrip("/") + "/"

    if not resolved.exists() or not resolved.is_dir():
        return {
            "ref": path_str,
            "path": str(resolved),
            "name": resolved.name,
            "is_dir": True,
            "error": f"Directory not found: {path_str}",
            "lines": 0,
            "total_lines": 0,
            "entries": 0,
            "truncated": False,
            "content": f"[Error: Directory '{display_name}' does not exist]",
            "size_bytes": 0,
        }

    entries: list[str] = []

    def _walk(curr: Path, depth: int, prefix: str):
        if depth > max_depth or len(entries) >= max_entries:
            return
        try:
            items = sorted(curr.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except Exception:
            return

        for i, item in enumerate(items):
            if item.name in IGNORED_DIRS:
                continue
            if len(entries) >= max_entries:
                entries.append(f"{prefix}... [remaining entries truncated]")
                return

            is_last = (i == len(items) - 1)
            marker = "└── " if is_last else "├── "
            child_prefix = prefix + ("    " if is_last else "│   ")

            if item.is_dir():
                entries.append(f"{prefix}{marker}{item.name}/")
                _walk(item, depth + 1, child_prefix)
            else:
                size_kb = item.stat().st_size / 1024 if item.is_file() else 0
                entries.append(f"{prefix}{marker}{item.name} ({size_kb:.1f} KB)")

    entries.append(f"{resolved.name}/")
    _walk(resolved, 1, "")

    tree_str = "\n".join(entries)
    entry_count = len(entries)

    return {
        "ref": path_str,
        "path": str(resolved),
        "name": resolved.name,
        "is_dir": True,
        "error": None,
        "lines": entry_count,
        "total_lines": entry_count,
        "entries": entry_count,
        "truncated": entry_count >= max_entries,
        "content": tree_str,
        "size_bytes": 0,
    }


def build_context_bundle(
    prompt: str,
    max_files: int = config.CONTEXT_MAX_FILES,
    max_lines: int = config.CONTEXT_MAX_LINES,
    base_dir: Path | str = ".",
    log: Optional[LogFn] = None,
) -> tuple[Optional[str], list[dict]]:
    """
    Extract file/dir references from prompt, read their contents safely,
    and assemble the system context preamble for the LLM.

    Returns:
        (context_preamble, metadata_list)
        If no files were referenced, returns (None, []).
    """
    _log = log or (lambda _: None)
    refs = extract_file_refs(prompt)
    if not refs:
        return None, []

    if len(refs) > max_files:
        ignored = refs[max_files:]
        refs = refs[:max_files]
        _log(f"↳ [CONTEXT] Capped at {max_files} files (ignored: {', '.join(ignored)})")

    metadata: list[dict] = []
    bundle_sections: list[str] = []

    for ref in refs:
        res = load_file_content(ref, max_lines=max_lines, base_dir=base_dir)
        metadata.append(res)

        if res.get("error"):
            _log(f"↳ [CONTEXT] ⚠ {res['error']}")
            bundle_sections.append(
                f"--- REFERENCE: {ref} ---\n{res['content']}\n--- END REFERENCE ---"
            )
        elif res.get("is_dir"):
            entries = res.get("entries", 0)
            _log(f"↳ [CONTEXT] Loaded directory {ref} ({entries} entries)")
            bundle_sections.append(
                f"--- DIRECTORY STRUCTURE: {ref} ({entries} entries) ---\n"
                f"{res['content']}\n"
                f"--- END DIRECTORY STRUCTURE ---"
            )
        else:
            lines = res.get("lines", 0)
            tot = res.get("total_lines", 0)
            size_kb = res.get("size_bytes", 0) / 1024
            trunc_msg = " [truncated]" if res.get("truncated") else ""
            _log(f"↳ [CONTEXT] Loaded {ref} ({lines}/{tot} lines{trunc_msg}, {size_kb:.1f} KB)")
            bundle_sections.append(
                f"--- FILE: {ref} ({lines}/{tot} lines, {size_kb:.1f} KB) ---\n"
                f"{res['content']}\n"
                f"--- END FILE: {ref} ---"
            )

    if not bundle_sections:
        return None, metadata

    preamble = (
        "The user has referenced the following workspace context in their prompt:\n\n"
        + "\n\n".join(bundle_sections)
        + "\n\nInstructions:\n"
        "- Answer the user's question accurately using the exact code and structure provided above.\n"
        "- When quoting or explaining code, refer to exact line numbers and symbol names where relevant.\n"
        "- Keep answers direct, technical, and concise.\n"
    )

    return preamble, metadata


def format_context_summary(metadata: list[dict]) -> list[str]:
    """
    Format a user-friendly report for the /context slash command in the UI.
    """
    if not metadata:
        return [
            "No file context currently loaded in this session.",
            "",
            "How to inject workspace context:",
            "  • Mention files with '@': '@pipeline.py explain stream_command'",
            "  • Mention directories: '@ui/ what modules exist here?'",
            "  • Mention multiple items: '@ui/theme.py @ui/console.py how are styles used?'",
            "  • Use TAB to auto-complete @file paths from your workspace.",
        ]

    lines = [
        f"Active context from last prompt ({len(metadata)} reference{'s' if len(metadata) > 1 else ''}):",
    ]
    for item in metadata:
        ref = item.get("ref", "unknown")
        if item.get("error"):
            lines.append(f"  ✗ @{ref} — {item['error']}")
        elif item.get("is_dir"):
            entries = item.get("entries", 0)
            lines.append(f"  📁 @{ref} — Directory ({entries} entries)")
        else:
            tot = item.get("total_lines", 0)
            inc = item.get("lines", 0)
            trunc = " (truncated)" if item.get("truncated") else ""
            size_kb = item.get("size_bytes", 0) / 1024
            lines.append(f"  📄 @{ref} — {inc}/{tot} lines{trunc} ({size_kb:.1f} KB)")

    lines.append("")
    lines.append("Tip: In your next prompt, you can reference other files using '@'.")
    return lines


def get_file_completions(prefix: str, base_dir: str = ".") -> list[str]:
    """
    Return matching file and directory paths starting with '@' for Tab completion.
    Supports directory traversal (e.g. '@ui/th' -> ['@ui/theme.py']).
    """
    raw = prefix.lstrip("@").strip()
    base_path = Path(base_dir).resolve()

    # Determine parent directory and stem
    normalized = raw.replace("\\", "/")
    if "/" in normalized:
        parent_part, stem_part = normalized.rsplit("/", 1)
        search_dir = (base_path / parent_part).resolve()
        prefix_tag = "@" + parent_part + "/"
    else:
        search_dir = base_path
        stem_part = normalized
        prefix_tag = "@"

    if not search_dir.exists() or not search_dir.is_dir():
        return []

    matches: list[str] = []
    try:
        for item in sorted(search_dir.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if item.name in IGNORED_DIRS:
                continue
            if item.name.lower().startswith(stem_part.lower()):
                suffix = "/" if item.is_dir() else ""
                matches.append(f"{prefix_tag}{item.name}{suffix}")
    except Exception:
        pass

    return matches[:20]
