"""Command-line entry point: ``usus``."""

from __future__ import annotations

import argparse
import json
import sys

import yaml

from . import __version__
from .config import Config
from .store import Store, WorkflowNotFound


def _hook(name: str) -> int:
    from .hooks import capture, session_start, stop_nudge
    from .hooks.common import run_hook

    handlers = {
        "capture": capture.handle,
        "stop": stop_nudge.handle,
        "session-start": session_start.handle,
    }
    return run_hook(name, handlers[name])


def _list(store: Store) -> int:
    workflows = store.list_workflows()
    if not workflows:
        print("No saved workflows.")
        return 0
    for wf in workflows:
        print(f"{wf.name}  (v{wf.version})  {wf.description}")
    return 0


def _show(store: Store, name: str) -> int:
    try:
        wf = store.get_workflow(name)
    except (WorkflowNotFound, ValueError):
        print(f"No workflow named {name!r}.", file=sys.stderr)
        return 1
    print(yaml.safe_dump(wf.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True))
    return 0


def _forget(store: Store, args: argparse.Namespace) -> int:
    if args.name:
        try:
            store.delete_workflow(args.name)
        except (WorkflowNotFound, ValueError):
            print(f"No workflow named {args.name!r}.", file=sys.stderr)
            return 1
        print(f"Deleted workflow {args.name}.")
        return 0
    if args.all:
        n = store.forget_sessions()
        w = 0
        for wf in store.list_workflows():
            store.delete_workflow(wf.name)
            w += 1
        print(f"Deleted {n} session files and {w} workflows.")
        return 0
    if args.sessions:
        print(f"Deleted {store.forget_sessions()} session files.")
        return 0
    print("Nothing to forget: pass a workflow NAME, --sessions or --all.", file=sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="usus", description="Workflow memory for Claude Code."
    )
    p.add_argument("--version", action="version", version=f"usus {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("serve", help="run the MCP server over stdio")

    hook = sub.add_parser("hook", help="run a Claude Code hook (reads JSON on stdin)")
    hook.add_argument("name", choices=["capture", "stop", "session-start"])

    sub.add_parser("list", help="list saved workflows")
    show = sub.add_parser("show", help="print a workflow as YAML")
    show.add_argument("name")

    forget = sub.add_parser("forget", help="delete captured data")
    forget.add_argument("name", nargs="?", help="delete one workflow")
    forget.add_argument("--sessions", action="store_true", help="delete all session logs")
    forget.add_argument("--all", action="store_true", help="delete sessions and workflows")

    sub.add_parser("path", help="print the data directory")
    sub.add_parser("config", help="print the effective configuration")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "serve":
        from .server import main as serve

        serve()
        return 0
    if args.command == "hook":
        return _hook(args.name)

    cfg = Config.load()
    store = Store(cfg.home)
    if args.command == "list":
        return _list(store)
    if args.command == "show":
        return _show(store, args.name)
    if args.command == "forget":
        return _forget(store, args)
    if args.command == "path":
        print(cfg.home)
        return 0
    if args.command == "config":
        data = {**cfg.__dict__, "home": str(cfg.home)}
        print(json.dumps(data, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
