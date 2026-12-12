"""Configuration: defaults, overridable by ``$USUS_HOME/config.json`` and env vars."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# usus's own tools: "mcp__usus__*" when added by hand, "mcp__plugin_usus_usus__*" via the plugin.
OWN_TOOLS = ["mcp__usus__*", "mcp__plugin_usus_usus__*"]
DEFAULT_IGNORE_TOOLS = [
    "Read", "Grep", "Glob", "TodoWrite", "ToolSearch", "Skill", "TaskCreate", "TaskUpdate",
    "TaskList", "TaskGet", *OWN_TOOLS,
]
# Only calls to these tools count toward the save-workflow nudge.
DEFAULT_NUDGE_TOOLS = ["mcp__*"]
_CONFIG_KEYS = (
    "ignore_tools", "nudge_tools", "nudge_min_calls", "retention_days", "max_chars",
    "nudge_enabled",
)


def usus_home() -> Path:
    """Data directory. ``USUS_HOME`` wins, else ``~/.usus``."""
    env = os.environ.get("USUS_HOME")
    return Path(env).expanduser() if env else Path.home() / ".usus"


@dataclass
class Config:
    home: Path = field(default_factory=usus_home)
    ignore_tools: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE_TOOLS))
    nudge_tools: list[str] = field(default_factory=lambda: list(DEFAULT_NUDGE_TOOLS))
    nudge_min_calls: int = 5
    retention_days: int = 30
    max_chars: int = 2000
    nudge_enabled: bool = True

    @classmethod
    def load(cls, home: Path | None = None) -> Config:
        """Load defaults, then merge any keys found in ``<home>/config.json``."""
        cfg = cls(home=home or usus_home())
        path = cfg.home / "config.json"
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            for key in _CONFIG_KEYS:
                if key in data:
                    setattr(cfg, key, data[key])
        return cfg
