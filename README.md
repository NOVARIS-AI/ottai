# Ottai

A small terminal coding agent for Claude, Grok or Gemini models.

## Setup

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=your-key
python3 ottai.py
```

Run it from the folder you want to work on.

| Provider | Variables |
|---|---|
| Anthropic (default) | `ANTHROPIC_API_KEY` |
| Grok | `OTTAI_PROVIDER=xai`, `XAI_API_KEY` |
| Gemini | `OTTAI_PROVIDER=gemini`, `GEMINI_API_KEY` |

## Run on GitHub Actions

1. Settings → Secrets and variables → Actions: add `ANTHROPIC_API_KEY`, `XAI_API_KEY` or `GEMINI_API_KEY`.
2. Actions → Run Ottai → Run workflow, and type a task.

File changes are pushed to a new `ottai/run-<id>` branch.
`--yes` approves every action without asking, and the agent could reach the API key,
so use tasks and repos you trust and set a spending limit on the key.

## Agents and skills

`python3 install.py` installs from [agency-agents](https://github.com/msitarzewski/agency-agents)
and [anthropics/skills](https://github.com/anthropics/skills) into `./.ottai`.
Their licenses apply. Only add repos you trust.

## Features

- File tools, shell commands and background tasks, with permission prompts
- Streaming, web search and fetch, image input (`@file.png`)
- Subagents, skills, custom commands, hooks
- MCP servers, local and remote
- Plan mode, undo, one-shot (`-p`)
- Saved sessions (`--continue`, `/resume`), `/init`, `/model`, `/usage`, task list
- Allow and deny permission rules
- `--sandbox` (Linux, needs `bwrap`, shell commands only)

`/help` lists commands.

## Config: `.ottai/config.json`

```json
{
  "mcpServers": {
    "local": {"command": "my-server", "args": []},
    "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${MY_TOKEN}"}}
  },
  "hooks": {"pre_tool": [], "post_tool": []},
  "permissions": {"allow": ["run_command(git status*)"], "deny": ["run_command(rm *)"]}
}
```
