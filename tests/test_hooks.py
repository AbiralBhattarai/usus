import json
import subprocess
import sys

from usus.hooks import capture, session_start, stop_nudge
from usus.models import Workflow


def _capture(cfg, store, tool, sid="s1", **extra):
    payload = {"session_id": sid, "tool_name": tool, "tool_input": {"x": 1},
               "tool_response": {"ok": True}, **extra}
    capture.handle(payload, cfg, store)


def test_capture_skips_ignored_tools(cfg, store):
    _capture(cfg, store, "Read")
    _capture(cfg, store, "mcp__usus__get_workflow")
    _capture(cfg, store, "mcp__plugin_usus_usus__list_workflows")
    _capture(cfg, store, "ToolSearch")
    _capture(cfg, store, "mcp__playwright__browser_click")
    assert [e["tool"] for e in store.read_session("s1")] == ["mcp__playwright__browser_click"]


def test_capture_redacts(cfg, store):
    capture.handle({"session_id": "s1", "tool_name": "mcp__x__login",
                    "tool_input": {"user": "me", "password": "p"},
                    "tool_response": "token=abc123"}, cfg, store)
    event = store.read_session("s1")[0]
    assert event["input"]["password"] == "[REDACTED]"
    assert "abc123" not in json.dumps(event)


def test_stop_nudges_once(cfg, store):
    for _ in range(5):
        _capture(cfg, store, "mcp__playwright__browser_click")
    out = stop_nudge.handle({"session_id": "s1"}, cfg, store)
    assert json.loads(out)["decision"] == "block"
    assert stop_nudge.handle({"session_id": "s1"}, cfg, store) is None


def test_stop_needs_enough_mcp_calls(cfg, store):
    for _ in range(10):
        _capture(cfg, store, "Bash")  # coding tools don't count
    for _ in range(4):
        _capture(cfg, store, "mcp__playwright__browser_click")
    assert stop_nudge.handle({"session_id": "s1"}, cfg, store) is None


def test_stop_respects_active_flag_and_saved(cfg, store):
    for _ in range(5):
        _capture(cfg, store, "mcp__a__b")
    assert stop_nudge.handle({"session_id": "s1", "stop_hook_active": True}, cfg, store) is None
    store.update_state("s1", saved=True)
    assert stop_nudge.handle({"session_id": "s1"}, cfg, store) is None


def test_session_start_lists_workflows(cfg, store, sample_workflow):
    out = json.loads(session_start.handle({"session_id": "s9"}, cfg, store))
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "No saved workflows" in ctx and "s9" in ctx

    store.save_workflow(Workflow.model_validate(sample_workflow))
    ctx = json.loads(session_start.handle({"session_id": "s9"}, cfg, store))[
        "hookSpecificOutput"]["additionalContext"]
    assert "youtube_post" in ctx and "post to youtube" in ctx


def _run_cli(home, *args, stdin=""):
    env = {**__import__("os").environ, "USUS_HOME": str(home)}
    return subprocess.run([sys.executable, "-m", "usus", *args], input=stdin.encode(),
                          capture_output=True, env=env, timeout=60)


def test_cli_hooks_end_to_end(home):
    for _ in range(5):
        r = _run_cli(home, "hook", "capture", stdin=json.dumps(
            {"session_id": "e2e", "tool_name": "mcp__fake__post_video",
             "tool_input": {"title": "hi"}, "tool_response": "ok"}))
        assert r.returncode == 0
    r = _run_cli(home, "hook", "stop", stdin=json.dumps({"session_id": "e2e"}))
    assert json.loads(r.stdout)["decision"] == "block"
    r = _run_cli(home, "hook", "session-start", stdin=json.dumps({"session_id": "e2e"}))
    assert "additionalContext" in r.stdout.decode()


def test_cli_hook_never_fails(home):
    r = _run_cli(home, "hook", "capture", stdin="not json{")
    assert r.returncode == 0
    assert (home / "errors.log").is_file()
