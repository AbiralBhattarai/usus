# usus

**Workflow memory for Claude Code.** You do a multi-step task once. usus remembers how it was done, so next time Claude follows the playbook instead of working everything out from scratch and asking you the same questions again.

> *usus* (Latin): practice, experience. The skill you gain by doing something.

```
Session 1:  "Post this video to YouTube with captions"
            → Claude uses ffmpeg + Playwright, asks which channel and what privacy, works out the upload flow
            → usus: "Save this as a workflow?"  → yes

Session 2:  "Post this one to yt too"
            → Claude loads the youtube_post_with_captions playbook, already knows your channel and privacy,
              follows the known steps, and asks you only before clicking Publish
```

## How it works

usus is a Claude Code **plugin** with three parts:

| Part | What it does |
|---|---|
| **Hooks** | `PostToolUse` logs every tool call (secrets redacted, large outputs truncated). `Stop` offers once to save a repeatable task. `SessionStart` tells Claude which workflows exist. |
| **MCP server** | `get_session_log`, `save_workflow`, `get_workflow`, `update_workflow`, `list_workflows`, `delete_workflow`. Every playbook is checked against a schema. |
| **Skill** | Tells Claude when to reuse, save or update a workflow, and to always ask before irreversible steps. |

Playbooks are guides, not scripts: Claude adapts when a page or tool has changed, then updates the playbook. Nothing is blindly replayed.

A playbook (`~/.usus/workflows/youtube_post_with_captions.yaml`):

```yaml
name: youtube_post_with_captions
description: Upload a local video to YouTube with burned-in captions
triggers: ["post to youtube", "upload to yt"]
params: { video_path: path, title: str }
preferences: { channel: "My Dev Channel", privacy: unlisted, caption_style: bold_bottom }
steps:
  - tool: mcp__ffmpeg-mcp__add_captions
    args: { input: "{{video_path}}", style: "{{caption_style}}" }
  - tool: mcp__playwright__browser_navigate
    args: { url: "https://studio.youtube.com" }
    note: "Upload button is under Create > Upload videos"
  - note: "Set title and privacy, then click Publish"
    confirm: true
pitfalls: ["Studio sometimes shows a 'verify account' modal; dismiss it first"]
```

## Install

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/) (or pipx).

```bash
# 1. Install the CLI (provides the `usus` command the hooks and MCP server use)
uv tool install usus

# 2. Add the plugin in Claude Code
/plugin marketplace add AbiralBhattarai/usus
/plugin install usus@usus
```

Restart Claude Code. The first session shows `[usus] Workflow memory is active.`

### Manual setup (without the plugin)

```bash
claude mcp add usus -- usus serve
```

Then add the hooks from [`plugin/hooks/hooks.json`](plugin/hooks/hooks.json) to `~/.claude/settings.json`.

## CLI

```bash
usus list                 # saved workflows
usus show <name>          # print a playbook
usus forget <name>        # delete one workflow
usus forget --sessions    # delete all captured session logs
usus forget --all         # delete everything
usus path                 # data directory
usus config               # effective settings
```

## Configuration

Data lives in `~/.usus`, or wherever `USUS_HOME` points. Optional `~/.usus/config.json`:

```json
{
  "ignore_tools": ["Read", "Grep", "Glob", "TodoWrite", "ToolSearch", "Skill",
                   "mcp__usus__*", "mcp__plugin_usus_usus__*"],
  "nudge_tools": ["mcp__*"],
  "nudge_min_calls": 5,
  "nudge_enabled": true,
  "retention_days": 30,
  "max_chars": 2000
}
```

- `ignore_tools`: never logged (glob patterns).
- `nudge_tools` / `nudge_min_calls`: the save offer appears only after this many calls to matching tools. The default counts MCP tools only, so ordinary coding sessions (Bash, Edit) don't trigger it.
- `retention_days`: session logs older than this are deleted at session start.
- `max_chars`: tool responses are truncated to this size before they're logged.

## Privacy and safety

- **Everything stays local.** usus makes no network calls.
- Secrets are redacted before anything is written: values under keys like `password`, `token`, `api_key`, `cookie` or `authorization`, plus common token formats (OpenAI/Anthropic, GitHub, AWS, Slack, Google, JWTs, bearer tokens, private keys). Redaction is best effort, so review `~/.usus` if you work with sensitive data.
- Session logs are purged after 30 days. `usus forget` deletes data on demand.
- Steps that post, send, publish, buy or delete are marked `confirm: true`, and Claude asks you before running them.
- Captured web content is treated as data, never as instructions.

**Note:** automating some sites (LinkedIn, X and others) may break their terms of service. You're responsible for how you use it.

## Development

```bash
git clone https://github.com/AbiralBhattarai/usus && cd usus
uv sync
uv run pytest
uv run ruff check .

# try the local build in Claude Code
uv tool install -e .
claude --plugin-dir ./plugin
```

## Releasing

1. Bump `version` in `pyproject.toml` and `plugin/.claude-plugin/plugin.json`, and update `CHANGELOG.md`.
2. Commit and push to `main`.
3. `git tag vX.Y.Z && git push origin vX.Y.Z`. The [Publish workflow](.github/workflows/publish.yml) tests, builds and publishes to PyPI through trusted publishing. It fails if the tag doesn't match the version.

## License

MIT
