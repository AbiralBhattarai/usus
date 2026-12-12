import os
import time

import pytest
from pydantic import ValidationError

from usus.models import Step, Workflow, apply_patch
from usus.store import WorkflowNotFound, safe_session_id


def test_step_needs_tool_or_note():
    with pytest.raises(ValidationError):
        Step()
    assert Step(note="do it").confirm is False


@pytest.mark.parametrize("name", ["Bad Name", "../etc", "", "UPPER", "a" * 65])
def test_invalid_names(name, sample_workflow):
    with pytest.raises(ValidationError):
        Workflow.model_validate({**sample_workflow, "name": name})


def test_yaml_round_trip(store, sample_workflow):
    wf = Workflow.model_validate(sample_workflow)
    path = store.save_workflow(wf)
    assert path.read_text(encoding="utf-8").startswith("name: youtube_post")
    loaded = store.get_workflow("youtube_post")
    assert loaded == wf
    assert [w.name for w in store.list_workflows()] == ["youtube_post"]


def test_save_refuses_overwrite(store, sample_workflow):
    wf = Workflow.model_validate(sample_workflow)
    store.save_workflow(wf)
    with pytest.raises(FileExistsError):
        store.save_workflow(wf)
    store.save_workflow(wf, overwrite=True)


def test_delete_and_missing(store, sample_workflow):
    store.save_workflow(Workflow.model_validate(sample_workflow))
    store.delete_workflow("youtube_post")
    with pytest.raises(WorkflowNotFound):
        store.get_workflow("youtube_post")


def test_broken_yaml_is_skipped(store, sample_workflow):
    store.save_workflow(Workflow.model_validate(sample_workflow))
    (store.workflows_dir / "broken.yaml").write_text("name: [oops", encoding="utf-8")
    assert [w.name for w in store.list_workflows()] == ["youtube_post"]


def test_apply_patch(sample_workflow):
    wf = Workflow.model_validate(sample_workflow)
    new = apply_patch(wf, {
        "preferences": {"privacy": "public", "channel": None, "tags": ["dev"]},
        "add_pitfalls": ["Upload can take a minute"],
        "description": "Upload a video",
    })
    assert new.version == 2
    assert new.preferences == {"privacy": "public", "tags": ["dev"]}
    assert new.pitfalls[-1] == "Upload can take a minute"
    assert new.description == "Upload a video"
    assert new.steps == wf.steps


def test_apply_patch_protected(sample_workflow):
    wf = Workflow.model_validate(sample_workflow)
    with pytest.raises(ValueError):
        apply_patch(wf, {"name": "other"})


def test_session_log_and_corrupt_line(store):
    store.append_event("s1", {"tool": "a"})
    with store.session_path("s1").open("a", encoding="utf-8") as f:
        f.write('{"tool": "half')
    store.append_event("s1", {"tool": "b"})
    # the corrupt line has no newline, so it merges with "b"'s line and both are skipped/kept
    tools = [e["tool"] for e in store.read_session("s1")]
    assert tools[0] == "a"


def test_safe_session_id():
    assert safe_session_id("abc-123_X") == "abc-123_X"
    weird = safe_session_id("../../etc/passwd")
    assert weird.startswith("h") and "/" not in weird
    assert safe_session_id(weird) == weird


def test_purge_old(store):
    store.append_event("old", {"tool": "a"})
    store.append_event("new", {"tool": "a"})
    past = time.time() - 40 * 86400
    os.utime(store.session_path("old"), (past, past))
    assert store.purge_old(30) == 1
    assert [s["session_id"] for s in store.list_sessions()] == ["new"]
