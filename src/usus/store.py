"""On-disk storage under ``$USUS_HOME``.

Layout::

    sessions/<session_id>.jsonl   raw captured tool calls, one JSON object per line
    state/<session_id>.json       per-session flags (nudged, saved)
    workflows/<name>.yaml         playbooks
    errors.log                    hook failures (hooks never crash Claude)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml

from .models import NAME_PATTERN, Workflow

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_NAME_RE = re.compile(NAME_PATTERN)


class WorkflowNotFound(KeyError):
    pass


def safe_session_id(session_id: str) -> str:
    """Make a session id safe to use as a file name."""
    if _SAFE_ID.match(session_id):
        return session_id
    return "h" + hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class Store:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.sessions_dir = self.home / "sessions"
        self.state_dir = self.home / "state"
        self.workflows_dir = self.home / "workflows"

    # ---- sessions -------------------------------------------------------------------------

    def session_path(self, session_id: str) -> Path:
        return self.sessions_dir / f"{safe_session_id(session_id)}.jsonl"

    def append_event(self, session_id: str, event: dict[str, Any]) -> None:
        path = self.session_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(event, ensure_ascii=False, default=str)
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")

    def read_session(self, session_id: str) -> list[dict[str, Any]]:
        path = self.session_path(session_id)
        if not path.is_file():
            return []
        events = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a half-written line from a crash; skip it
        return events

    def list_sessions(self) -> list[dict[str, Any]]:
        """Sessions, most recently modified first."""
        if not self.sessions_dir.is_dir():
            return []
        files = sorted(self.sessions_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime,
                       reverse=True)
        return [
            {"session_id": p.stem, "modified": time.strftime(
                "%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime))}
            for p in files
        ]

    def latest_session_id(self) -> str | None:
        sessions = self.list_sessions()
        return sessions[0]["session_id"] if sessions else None

    def purge_old(self, days: int) -> int:
        """Delete session logs and state older than ``days``. Returns files removed."""
        if days <= 0:
            return 0
        cutoff = time.time() - days * 86400
        removed = 0
        for folder, pattern in ((self.sessions_dir, "*.jsonl"), (self.state_dir, "*.json")):
            if not folder.is_dir():
                continue
            for p in folder.glob(pattern):
                try:
                    if p.stat().st_mtime < cutoff:
                        p.unlink()
                        removed += 1
                except OSError:
                    pass
        return removed

    def forget_sessions(self) -> int:
        removed = 0
        for folder in (self.sessions_dir, self.state_dir):
            if folder.is_dir():
                for p in folder.iterdir():
                    if p.is_file():
                        p.unlink()
                        removed += 1
        return removed

    # ---- per-session state ----------------------------------------------------------------

    def get_state(self, session_id: str) -> dict[str, Any]:
        path = self.state_dir / f"{safe_session_id(session_id)}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def update_state(self, session_id: str, **changes: Any) -> dict[str, Any]:
        state = self.get_state(session_id)
        state.update(changes)
        path = self.state_dir / f"{safe_session_id(session_id)}.json"
        _atomic_write(path, json.dumps(state))
        return state

    # ---- workflows ------------------------------------------------------------------------

    def workflow_path(self, name: str) -> Path:
        if not _NAME_RE.match(name):
            raise ValueError(
                f"invalid workflow name {name!r}: use lowercase letters, digits, '_' or '-'"
            )
        return self.workflows_dir / f"{name}.yaml"

    def save_workflow(self, wf: Workflow, overwrite: bool = False) -> Path:
        path = self.workflow_path(wf.name)
        if path.exists() and not overwrite:
            raise FileExistsError(
                f"workflow {wf.name!r} already exists; use update_workflow or overwrite=true"
            )
        data = wf.model_dump(exclude_none=True)
        for step in data["steps"]:  # keep the YAML readable: omit the default confirm: false
            if not step.get("confirm"):
                step.pop("confirm", None)
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
        _atomic_write(path, text)
        return path

    def get_workflow(self, name: str) -> Workflow:
        path = self.workflow_path(name)
        if not path.is_file():
            raise WorkflowNotFound(name)
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return Workflow.model_validate(data)

    def list_workflows(self) -> list[Workflow]:
        if not self.workflows_dir.is_dir():
            return []
        out = []
        for p in sorted(self.workflows_dir.glob("*.yaml")):
            try:
                out.append(self.get_workflow(p.stem))
            except Exception:  # noqa: BLE001 - a hand-broken file shouldn't hide the rest
                continue
        return out

    def delete_workflow(self, name: str) -> None:
        path = self.workflow_path(name)
        if not path.is_file():
            raise WorkflowNotFound(name)
        path.unlink()

    # ---- errors ---------------------------------------------------------------------------

    def log_error(self, where: str, message: str) -> None:
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            with (self.home / "errors.log").open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} [{where}] {message}\n")
        except OSError:
            pass
