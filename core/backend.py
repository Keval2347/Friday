"""
core/backend.py

The one file that knows about both the UI's PromptResult type and the
real agent pipeline. Everything else (ui/, core/controller.py) stays
backend-agnostic.

Provides two paths:
  - respond()  → non-streaming (build / slash / fallback chat)
  - stream()   → streaming async generator for chat (returns None if not applicable)
"""
from __future__ import annotations

from core.controller import PromptResult
from pipeline import process_command, stream_command


async def respond(text: str, log) -> PromptResult:
    reply_lines, response_type = await process_command(text, log=log)
    return PromptResult(
        user_text=text,
        reply_lines=reply_lines,
        backend_connected=True,
        response_type=response_type,
    )


async def stream(text: str, log):
    """
    Attempt to get a streaming generator for the given input.
    Returns an AsyncGenerator[str, None] for chat intent, or None
    for slash/build intent (caller should use respond() instead).
    """
    return await stream_command(text, log=log)
