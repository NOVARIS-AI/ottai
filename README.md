# Ottai

A small terminal coding agent for Claude, Grok or OpenRouter models.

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
| OpenRouter | `OTTAI_PROVIDER=openrouter`, `OPENROUTER_API_KEY`, `OTTAI_MODEL` |

## Agents and skills

`python3 install.py` installs from [agency-agents](https://github.com/msitarzewski/agency-agents)
and [anthropics/skills](https://github.com/anthropics/skills) into `./.ottai`.
Their licenses apply. Only add repos you trust.

## Features

- File tools, shell commands and background tasks, with permission prompts
- Streaming, web search and fetch, image input (`@file.png`)
- Subagents, skills, custom commands, hooks
- MCP servers, local and remote
- Plan mode, undo, session resume (`--continue`), one-shot (`-p`)
- `--sandbox` (Linux, needs `bwrap`, shell commands only)

`/help` lists commands.

## Config: `.ottai/config.json`

```json
{
  "mcpServers": {
    "local": {"command": "my-server", "args": []},
    "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${MY_TOKEN}"}}
  },
  "hooks": {"pre_tool": [], "post_tool": []}
}
```
