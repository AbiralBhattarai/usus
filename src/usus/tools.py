"""MCP tool definitions and their pure-Python implementations.

Kept separate from the transport (``server.py``) so they're easy to unit test.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from .config import Config
from .models import Workflow, apply_patch, now_iso
from .redact import truncate
from .store import Store, WorkflowNotFound, safe_session_id

_STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "description": "Tool name, e.g. mcp__playwright__browser_click"},
        "args": {
            "type": "object",
            "description": "Argument template. Use {{param}} / {{preference}} placeholders.",
        },
        "note": {"type": "string", "description": "What to do / tips for this step"},
        "confirm": {
            "type": "boolean",
            "description": "true if the user must approve before this step (post, send, buy, "
            "delete, publish)",
        },
    },
    "additionalProperties": False,
}

_SESSION_ID = {
    "type": "string",
    "description": "The usus session_id (shown in the SessionStart context). Optional.",
}

TOOL_DEFS: list[dict[str, Any]] = [
    {
        "name": "get_session_log",
        "description": (
            "Return the tool calls captured in a Claude Code session (redacted). Use it to "
            "turn a finished task into a playbook with save_workflow. Defaults to the most "
            "recent session."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "session_id": _SESSION_ID,
                "last": {"type": "integer", "minimum": 1,
                         "description": "Only return the last N calls"},
                "full": {"type": "boolean",
                         "description": "Include full captured responses (default: trimmed)"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "save_workflow",
        "description": (
            "Save a reusable playbook for a multi-step task so future sessions can redo it "
            "without rediscovering the steps or re-asking the user. Generalize per-run values "
            "into params; store the user's choices in preferences; set confirm on irreversible "
            "steps. Don't store secrets."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "pattern": "^[a-z0-9][a-z0-9_-]{0,63}$",
                         "description": "snake_case id, e.g. youtube_post_with_captions"},
                "description": {"type": "string", "description": "One line: what it does"},
                "triggers": {"type": "array", "items": {"type": "string"},
                             "description": "Phrases the user might say to ask for it"},
                "params": {"type": "object", "additionalProperties": {"type": "string"},
                           "description": "Per-run inputs: name -> description/type"},
                "preferences": {"type": "object",
                                "description": "Remembered user answers, e.g. {privacy: unlisted}"},
                "steps": {"type": "array", "minItems": 1, "items": _STEP_SCHEMA},
                "pitfalls": {"type": "array", "items": {"type": "string"},
                             "description": "Gotchas learned while doing the task"},
                "source_session_id": _SESSION_ID,
                "overwrite": {"type": "boolean", "description": "Replace an existing workflow"},
            },
            "required": ["name", "description", "steps"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_workflows",
        "description": "List saved workflows (name, description, triggers, params).",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_workflow",
        "description": (
            "Load a saved playbook. Follow its steps, adapting if the UI or tools changed. Use "
            "its preferences without re-asking; ask only for params you don't know; always get "
            "user approval before steps with confirm: true."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "session_id": _SESSION_ID},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "update_workflow",
        "description": (
            "Improve a saved playbook after a run. Top-level fields in patch replace the old "
            "ones, except: preferences are merged (null deletes a key), and add_pitfalls / "
            "add_triggers append. Bumps the version."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "patch": {
                    "type": "object",
                    "properties": {
                        "description": {"type": "string"},
                        "triggers": {"type": "array", "items": {"type": "string"}},
                        "params": {"type": "object", "additionalProperties": {"type": "string"}},
                        "preferences": {"type": "object"},
                        "steps": {"type": "array", "minItems": 1, "items": _STEP_SCHEMA},
                        "pitfalls": {"type": "array", "items": {"type": "string"}},
                        "add_pitfalls": {"type": "array", "items": {"type": "string"}},
                        "add_triggers": {"type": "array", "items": {"type": "string"}},
                    },
                    "additionalProperties": False,
                },
            },
            "required": ["name", "patch"],
            "additionalProperties": False,
        },
    },
    {
        "name": "delete_workflow",
        "description": "Delete a saved workflow. Only when the user asks.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
]


class ToolError(Exception):
    """A user-facing error returned to the model as an error result."""


def _require(args: dict[str, Any], key: str) -> Any:
    if key not in args or args[key] in (None, ""):
        raise ToolError(f"missing required argument: {key}")
    return args[key]


def _validation_message(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err["loc"]) or "(root)"
        parts.append(f"{loc}: {err['msg']}")
    return "invalid workflow: " + "; ".join(parts)


def get_session_log(store: Store, args: dict[str, Any]) -> dict[str, Any]:
    session_id = args.get("session_id") or store.latest_session_id()
    if not session_id:
        return {"session_id": None, "calls": [], "note": "no sessions captured yet"}
    events = store.read_session(session_id)
    if not events and args.get("session_id"):
        recent = [s["session_id"] for s in store.list_sessions()[:5]]
        raise ToolError(f"no captured calls for session {session_id!r}; recent: {recent}")
    total = len(events)
    if args.get("last"):
        events = events[-int(args["last"]):]
    if not args.get("full"):
        events = [{**e, "response": truncate(str(e.get("response", "")), 500)} for e in events]
    return {"session_id": safe_session_id(session_id), "total_calls": total, "calls": events}


def save_workflow(store: Store, args: dict[str, Any]) -> dict[str, Any]:
    data = {k: v for k, v in args.items() if k not in ("overwrite", "source_session_id")}
    sid = args.get("source_session_id")
    if sid:
        data["source_sessions"] = [safe_session_id(sid)]
    overwrite = bool(args.get("overwrite"))
    if overwrite:
        try:
            old = store.get_workflow(_require(args, "name"))
            data.setdefault("created_at", old.created_at)
            data["version"] = old.version + 1
            data["source_sessions"] = list(
                dict.fromkeys(old.source_sessions + data.get("source_sessions", []))
            )
        except (WorkflowNotFound, ValueError):
            pass
    try:
        wf = Workflow.model_validate(data)
    except ValidationError as exc:
        raise ToolError(_validation_message(exc)) from exc
    try:
        path = store.save_workflow(wf, overwrite=overwrite)
    except (FileExistsError, ValueError) as exc:
        raise ToolError(str(exc)) from exc
    if sid:
        store.update_state(sid, saved=True)
    return {"saved": wf.name, "version": wf.version, "path": str(path)}


def list_workflows(store: Store, args: dict[str, Any]) -> dict[str, Any]:
    return {"workflows": [wf.summary() for wf in store.list_workflows()]}


def get_workflow(store: Store, args: dict[str, Any]) -> dict[str, Any]:
    name = _require(args, "name")
    try:
        wf = store.get_workflow(name)
    except WorkflowNotFound:
        names = [w.name for w in store.list_workflows()]
        raise ToolError(f"no workflow named {name!r}; available: {names}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    if args.get("session_id"):
        store.update_state(args["session_id"], used_workflow=name, used_at=now_iso())
    return wf.model_dump(exclude_none=True)


def update_workflow(store: Store, args: dict[str, Any]) -> dict[str, Any]:
    name = _require(args, "name")
    patch = _require(args, "patch")
    if not isinstance(patch, dict):
        raise ToolError("patch must be an object")
    try:
        wf = store.get_workflow(name)
    except WorkflowNotFound:
        raise ToolError(f"no workflow named {name!r}") from None
    try:
        new = apply_patch(wf, patch)
    except ValidationError as exc:
        raise ToolError(_validation_message(exc)) from exc
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    store.save_workflow(new, overwrite=True)
    return {"updated": new.name, "version": new.version}


def delete_workflow(store: Store, args: dict[str, Any]) -> dict[str, Any]:
    name = _require(args, "name")
    try:
        store.delete_workflow(name)
    except WorkflowNotFound:
        raise ToolError(f"no workflow named {name!r}") from None
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return {"deleted": name}


HANDLERS = {
    "get_session_log": get_session_log,
    "save_workflow": save_workflow,
    "list_workflows": list_workflows,
    "get_workflow": get_workflow,
    "update_workflow": update_workflow,
    "delete_workflow": delete_workflow,
}


def dispatch(cfg: Config, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    handler = HANDLERS.get(name)
    if handler is None:
        raise ToolError(f"unknown tool: {name}")
    return handler(Store(cfg.home), args or {})
