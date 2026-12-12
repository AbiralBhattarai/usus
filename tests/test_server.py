import json
import os
import subprocess
import sys

import pytest

from usus.tools import TOOL_DEFS, ToolError, dispatch


def test_tool_names():
    assert {t["name"] for t in TOOL_DEFS} == {
        "get_session_log", "save_workflow", "list_workflows", "get_workflow",
        "update_workflow", "delete_workflow",
    }


def test_full_tool_flow(cfg, store, sample_workflow):
    store.append_event("s1", {"tool": "mcp__fake__post", "input": {}, "response": "x" * 900})
    log = dispatch(cfg, "get_session_log", {})
    assert log["session_id"] == "s1" and log["total_calls"] == 1
    assert len(log["calls"][0]["response"]) < 600

    saved = dispatch(cfg, "save_workflow", {**sample_workflow, "source_session_id": "s1"})
    assert saved["version"] == 1
    assert store.get_state("s1")["saved"] is True

    names = [w["name"] for w in dispatch(cfg, "list_workflows", {})["workflows"]]
    assert names == ["youtube_post"]

    wf = dispatch(cfg, "get_workflow", {"name": "youtube_post", "session_id": "s2"})
    assert wf["preferences"]["privacy"] == "unlisted"
    assert store.get_state("s2")["used_workflow"] == "youtube_post"

    upd = dispatch(cfg, "update_workflow",
                   {"name": "youtube_post", "patch": {"preferences": {"privacy": "public"}}})
    assert upd["version"] == 2

    resaved = dispatch(cfg, "save_workflow", {**sample_workflow, "overwrite": True})
    assert resaved["version"] == 3

    dispatch(cfg, "delete_workflow", {"name": "youtube_post"})
    assert dispatch(cfg, "list_workflows", {})["workflows"] == []


@pytest.mark.parametrize("name,args,match", [
    ("save_workflow", {"name": "x", "description": "d", "steps": []}, "steps"),
    ("save_workflow", {"name": "Bad!", "description": "d", "steps": [{"note": "n"}]}, "name"),
    ("get_workflow", {"name": "nope"}, "no workflow"),
    ("get_workflow", {"name": "../x"}, "invalid workflow name"),
    ("update_workflow", {"name": "nope", "patch": {}}, "no workflow"),
    ("nope", {}, "unknown tool"),
])
def test_errors(cfg, name, args, match):
    with pytest.raises(ToolError, match=match):
        dispatch(cfg, name, args)


def test_save_duplicate_errors(cfg, sample_workflow):
    dispatch(cfg, "save_workflow", sample_workflow)
    with pytest.raises(ToolError, match="already exists"):
        dispatch(cfg, "save_workflow", sample_workflow)


class StdioClient:
    """Minimal newline-delimited JSON-RPC client, like Claude Code talks to MCP servers."""

    def __init__(self, home):
        env = {**os.environ, "USUS_HOME": str(home)}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "usus", "serve"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        )
        self.next_id = 0

    def send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self.next_id += 1
            msg["id"] = self.next_id
        self.proc.stdin.write((json.dumps(msg) + "\n").encode())
        self.proc.stdin.flush()
        if notify:
            return None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(self.proc.stderr.read().decode())
            reply = json.loads(line)
            if reply.get("id") == self.next_id:
                return reply

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def test_stdio_server(home, sample_workflow):
    client = StdioClient(home)
    try:
        init = client.send("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        })
        assert init["result"]["serverInfo"]["name"] == "usus"
        client.send("notifications/initialized", notify=True)

        tools = client.send("tools/list")["result"]["tools"]
        assert {t["name"] for t in tools} >= {"save_workflow", "get_workflow"}
        assert all("inputSchema" in t for t in tools)

        res = client.send("tools/call", {"name": "save_workflow", "arguments": sample_workflow})
        assert not res["result"].get("isError")
        assert json.loads(res["result"]["content"][0]["text"])["saved"] == "youtube_post"

        res = client.send("tools/call", {"name": "get_workflow", "arguments": {"name": "nope"}})
        assert res["result"]["isError"] is True
    finally:
        client.close()
