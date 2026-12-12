"""PostToolUse hook: append each tool call (redacted, truncated) to the session log."""

from __future__ import annotations

from typing import Any

from ..config import Config
from ..models import now_iso
from ..redact import compact, redact
from ..store import Store
from .common import matches_any


def handle(payload: dict[str, Any], cfg: Config, store: Store) -> str | None:
    session_id = payload.get("session_id")
    tool = payload.get("tool_name")
    if not session_id or not tool:
        return None
    if matches_any(tool, cfg.ignore_tools):
        return None

    event = {
        "ts": now_iso(),
        "tool": tool,
        "input": redact(payload.get("tool_input"), cfg.max_chars),
        "response": compact(payload.get("tool_response"), cfg.max_chars),
    }
    if payload.get("cwd"):
        event["cwd"] = payload["cwd"]
    store.append_event(session_id, event)
    return None
