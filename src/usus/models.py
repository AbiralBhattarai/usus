"""Playbook schema."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NAME_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,63}$"


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class Step(BaseModel):
    """One step of a playbook: a tool call template, a human/agent note, or both."""

    model_config = ConfigDict(extra="forbid")

    tool: str | None = Field(None, description="Tool name, e.g. mcp__playwright__browser_click")
    args: dict[str, Any] | None = Field(
        None, description="Argument template; use {{param}} or {{preference}} placeholders"
    )
    note: str | None = Field(None, description="What this step does / how to do it")
    confirm: bool = Field(False, description="Ask the user before running this step")

    @model_validator(mode="after")
    def _needs_content(self) -> Step:
        if not self.tool and not self.note:
            raise ValueError("a step needs a 'tool' or a 'note'")
        return self


class Workflow(BaseModel):
    """A guided playbook Claude follows to redo a task."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., pattern=NAME_PATTERN)
    description: str = Field(..., min_length=1)
    triggers: list[str] = Field(default_factory=list)
    params: dict[str, str] = Field(
        default_factory=dict, description="Inputs that change per run: name -> description/type"
    )
    preferences: dict[str, Any] = Field(
        default_factory=dict, description="Remembered user answers; don't ask again"
    )
    steps: list[Step] = Field(..., min_length=1)
    pitfalls: list[str] = Field(default_factory=list)
    version: int = 1
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)
    source_sessions: list[str] = Field(default_factory=list)

    @field_validator("triggers", "pitfalls")
    @classmethod
    def _strip_empty(cls, v: list[str]) -> list[str]:
        return [s.strip() for s in v if s and s.strip()]

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "triggers": self.triggers,
            "params": list(self.params),
            "steps": len(self.steps),
            "version": self.version,
            "updated_at": self.updated_at,
        }


# Fields a caller may not set through update_workflow.
PROTECTED_FIELDS = {"name", "version", "created_at", "updated_at"}


def apply_patch(wf: Workflow, patch: dict[str, Any]) -> Workflow:
    """Return an updated copy.

    Top-level fields are replaced, except ``preferences`` (merged; a ``null`` value deletes
    the key) and the convenience keys ``add_pitfalls`` / ``add_triggers`` (appended).
    """
    bad = PROTECTED_FIELDS & patch.keys()
    if bad:
        raise ValueError(f"cannot patch protected field(s): {', '.join(sorted(bad))}")

    data = wf.model_dump()
    patch = dict(patch)

    prefs = patch.pop("preferences", None)
    if prefs is not None:
        if not isinstance(prefs, dict):
            raise ValueError("'preferences' must be an object")
        merged = dict(data["preferences"])
        for k, v in prefs.items():
            if v is None:
                merged.pop(k, None)
            else:
                merged[k] = v
        data["preferences"] = merged

    for key, target in (("add_pitfalls", "pitfalls"), ("add_triggers", "triggers")):
        extra = patch.pop(key, None)
        if extra:
            items = [extra] if isinstance(extra, str) else list(extra)
            data[target] = data[target] + [i for i in items if i not in data[target]]

    data.update(patch)
    data["version"] = wf.version + 1
    data["updated_at"] = now_iso()
    return Workflow.model_validate(data)
