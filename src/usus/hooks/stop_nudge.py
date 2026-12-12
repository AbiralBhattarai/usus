"""Stop hook: once per session, nudge Claude to offer saving a repeatable task.

Fires only when the session made at least ``nudge_min_calls`` calls to tools matching
``nudge_tools`` (default: any MCP tool), nothing was saved yet, and no saved workflow
was already used. Plain coding sessions (Bash/Edit/Write) don't trigger it by default.
"""

from __future__ import annotations

import json
from typing import Any

from ..config import Config
from ..store import Store, safe_session_id
from .common import matches_any


def build_reason(session_id: str, count: int, tools: list[str]) -> str:
    shown = ", ".join(tools[:8]) + (", ..." if len(tools) > 8 else "")
    return (
        f"[usus] This session made {count} tool calls ({shown}). If it was a task the user "
        "is likely to repeat, ask them in one short sentence whether to save it as a "
        "reusable workflow. If they agree: call the usus get_session_log tool with "
        f'session_id="{session_id}", then the usus save_workflow tool. Turn values that change '
        "per run into params, store the user's choices as preferences, and set confirm: true "
        "on any step that posts, sends, publishes, buys or deletes. If the work was one-off "
        "or exploratory, don't mention this and just stop."
    )


def handle(payload: dict[str, Any], cfg: Config, store: Store) -> str | None:
    if not cfg.nudge_enabled or payload.get("stop_hook_active"):
        return None
    session_id = payload.get("session_id")
    if not session_id:
        return None

    state = store.get_state(session_id)
    if state.get("nudged") or state.get("saved") or state.get("used_workflow"):
        return None

    events = store.read_session(session_id)
    counted = [e["tool"] for e in events if matches_any(e.get("tool", ""), cfg.nudge_tools)]
    if len(counted) < cfg.nudge_min_calls:
        return None

    store.update_state(session_id, nudged=True)
    distinct = list(dict.fromkeys(counted))
    reason = build_reason(safe_session_id(session_id), len(counted), distinct)
    return json.dumps({"decision": "block", "reason": reason})
