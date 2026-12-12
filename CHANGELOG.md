# Changelog

## 0.1.0 (unreleased)

- First release.
- Hooks: `PostToolUse` capture with redaction and truncation, a once-per-session `Stop` nudge to save, and a `SessionStart` workflow listing with log purge.
- MCP server (low-level MCP Python SDK): `get_session_log`, `save_workflow`, `list_workflows`, `get_workflow`, `update_workflow`, `delete_workflow`.
- Claude Code plugin with a skill, plus the CLI commands `list`, `show`, `forget`, `path` and `config`.
