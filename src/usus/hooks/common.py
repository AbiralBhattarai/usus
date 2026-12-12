"""Shared plumbing for Claude Code hook entry points.

Every hook reads one JSON object from stdin, may print to stdout, and always exits 0:
a broken memory plugin must never break the user's Claude session. Failures go to
``$USUS_HOME/errors.log``.
"""

from __future__ import annotations

import json
import sys
import traceback
from collections.abc import Callable
from fnmatch import fnmatchcase
from typing import Any

from ..config import Config
from ..store import Store

Handler = Callable[[dict[str, Any], Config, Store], str | None]


def matches_any(name: str, patterns: list[str]) -> bool:
    return any(fnmatchcase(name, p) for p in patterns)


def read_payload() -> dict[str, Any]:
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    if not raw.strip():
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def run_hook(name: str, handler: Handler) -> int:
    cfg = Config.load()
    store = Store(cfg.home)
    try:
        payload = read_payload()
        out = handler(payload, cfg, store)
        if out:
            sys.stdout.write(out)
            sys.stdout.flush()
    except Exception as exc:  # noqa: BLE001
        store.log_error(f"hook:{name}", f"{exc!r}\n{traceback.format_exc()}")
    return 0
