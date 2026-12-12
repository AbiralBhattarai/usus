"""stdio MCP server, built on the official MCP Python SDK's low-level ``Server``."""

from __future__ import annotations

import json
from typing import Any

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import __version__
from .config import Config
from .tools import TOOL_DEFS, ToolError, dispatch

INSTRUCTIONS = (
    "usus is workflow memory for multi-step tasks. Before working out a task from scratch, "
    "check whether a saved workflow covers it (the SessionStart context lists them, or call "
    "list_workflows) and load it with get_workflow. After finishing a repeatable task, offer "
    "to save it with save_workflow. When a run reveals new preferences or a changed step, "
    "call update_workflow."
)


def _text(payload: Any) -> list[types.TextContent]:
    return [types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False, indent=2))]


def build_server(cfg: Config | None = None) -> Server:
    cfg = cfg or Config.load()
    tools = [types.Tool(**t) for t in TOOL_DEFS]

    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def on_call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            result = dispatch(cfg, params.name, params.arguments)
        except ToolError as exc:
            return types.CallToolResult(content=_text({"error": str(exc)}), is_error=True)
        except Exception as exc:  # noqa: BLE001
            return types.CallToolResult(
                content=_text({"error": f"internal error: {exc!r}"}), is_error=True
            )
        return types.CallToolResult(content=_text(result))

    return Server(
        "usus",
        version=__version__,
        instructions=INSTRUCTIONS,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


async def _serve() -> None:
    server = build_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    anyio.run(_serve)
