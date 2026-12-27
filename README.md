# Ottai

A small terminal coding agent for Claude, Grok or Gemini models.

## Download

Get the file for your computer from the `desktop-latest` release, open it, and finish setup in the
browser: pick a provider and paste an API key. Nothing else to install. The files are not code-signed,
so Windows and macOS will warn you. `--reset` shows setup again.

Built in: simple 3D models, slideshow and title videos, and AI video with a Gemini key (billed by Google).
Blender is only needed for detailed 3D.

## From source

```bash
python start.py
```

It installs everything, asks for your API key once, and prints the link for the web app.

**Android:** download `ottai.apk` from the repo's `apk-latest` release, install it, and paste the link.
The phone and computer must be on the same network (or use a tunnel). The wake word works while the app is open.

## Assistant features

3D display, wake word ("Jarvis" or "Ottai"), voice replies, memory (`/memory`, `/forget`),
reminders, system status and `/briefing`. With `--computer`: on-screen pointing, and Ctrl+Space
to talk (`pip install pynput`).

## Setup

```bash
pip install .
export ANTHROPIC_API_KEY=your-key
ottai
```

Run it from the folder you want to work on.

| Provider | Variables |
|---|---|
| Anthropic (default) | `ANTHROPIC_API_KEY` |
| Grok | `OTTAI_PROVIDER=xai`, `XAI_API_KEY` |
| Gemini | `OTTAI_PROVIDER=gemini`, `GEMINI_API_KEY` |

## Web app and voice

`ottai --web` prints a private link. Add `--lan` to reach it from other
devices on your network, and `--cert cert.pem --key key.pem` for HTTPS, which phone
microphones require. A tunnel such as Tailscale also works for HTTPS.

The computer running Ottai does the work; other devices are remote controls.

## Screen control

`pip install pyautogui pillow`, then `ottai --computer` (add `--web` for voice).
Every action asks first. Move the mouse into a screen corner to abort.

## Services

`/mcp` lists 20 services; `/mcp add notion` connects one. Login services open a browser
on the computer running Ottai. GitHub needs `GITHUB_TOKEN`.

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
- Streaming, web search and fetch, image and PDF input (`@file.png`, `@file.pdf`; PDF is Anthropic only)
- Full-screen interface (`--tui`)
- Subagents (read-only and editing), skills, custom commands, hooks
- MCP servers, local and remote (`"oauth": true` for browser login)
- Plan mode, undo (including shell command changes, needs git), one-shot (`-p`)
- Saved sessions (`--continue`, `/resume`), `/init`, `/model`, `/usage`, task list
- Allow and deny permission rules
- `--sandbox` (Linux with `bwrap`, or macOS; shell commands only)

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

## 3D generation

Install [Blender](https://www.blender.org) so `blender` is on PATH, then ask for a model
("make a low-poly rocket"). Ottai writes a Blender script, shows it for approval, and saves
`.glb` or `.stl` files in `models/`. The web app and Android app show `.glb` files in a 3D viewer.

## Development

```bash
pip install -e ".[dev]"
pytest
```

See [SECURITY.md](SECURITY.md) before using `--lan`.
