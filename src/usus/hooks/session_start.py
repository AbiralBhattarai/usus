"""SessionStart hook: tell Claude which workflows exist and the current session id.

Also purges session logs older than ``retention_days``.
"""

from __future__ import annotations

import json
from typing import Any

from ..config import Config
from ..store import Store, safe_session_id

MAX_LISTED = 50


def build_context(session_id: str | None, store: Store) -> str:
    sid = f" Current session_id: {safe_session_id(session_id)}." if session_id else ""
    workflows = store.list_workflows()
    if not workflows:
        return (f"[usus] Workflow memory is active.{sid} No saved workflows yet. After a "
                "repeatable multi-step task, the usus save_workflow tool can store it.")

    lines = [
        f"[usus] Workflow memory is active.{sid}",
        "Saved workflows: when the user asks for one of these tasks, call the usus "
        "get_workflow tool (pass this session_id) and follow the playbook instead of "
        "working the steps out again. Use its stored preferences without re-asking.",
    ]
    for wf in workflows[:MAX_LISTED]:
        trig = f" (triggers: {', '.join(wf.triggers)})" if wf.triggers else ""
        lines.append(f"- {wf.name}: {wf.description}{trig}")
    if len(workflows) > MAX_LISTED:
        lines.append(f"- ...and {len(workflows) - MAX_LISTED} more (usus list_workflows tool)")
    return "\n".join(lines)


def handle(payload: dict[str, Any], cfg: Config, store: Store) -> str | None:
    store.purge_old(cfg.retention_days)
    context = build_context(payload.get("session_id"), store)
    return json.dumps(
        {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}
    )
