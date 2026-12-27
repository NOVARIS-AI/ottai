"""Command line entry point and slash commands."""
import json
import sys
import time
from pathlib import Path

import anthropic

from . import background, catalog, computer, core, extras, jarvis, providers, ui
from .core import CWD, PROVIDER, TOOLS, compact, state, turn, undo

SESSIONS = CWD / ".ottai" / "sessions"
COMPACT_AT = 120_000  # input tokens
HELP = ("/help  /clear  /compact  /plan  /undo  /commands  /agents  /agent <name>  /tasks  /exit\n"
        "/init  /model <id>  /usage  /resume [number]  /mcp  /briefing  /memory  /forget\n"
        "@image.png or @file.pdf attaches a file. End a line with \\ to continue it.\n"
        "Ctrl+C (Esc with --tui) stops the current task.")



def saved_sessions():
    return sorted(SESSIONS.glob("*.json"), reverse=True)


def load(path):
    messages = json.loads(path.read_text())
    if PROVIDER == "anthropic":  # drop fields only other providers understand
        for m in messages:
            for b in m["content"] if isinstance(m["content"], list) else []:
                b.pop("extra", None)
    return messages


def new_session():
    return SESSIONS / f"{time.strftime('%Y%m%d-%H%M%S')}.json"


def title(path):
    first = json.loads(path.read_text())[0]["content"]
    if not isinstance(first, str):
        first = next((b["text"] for b in first if b["type"] == "text"), "")
    return " ".join(first.split())[:60]


def handle(client, chat, prompt):
    """Run one command or task. Returns False to quit."""
    if prompt in ("/exit", "exit", "quit"):
        return False
    if prompt == "/help":
        print(HELP)
    elif prompt == "/clear":
        chat["messages"], chat["session"] = [], new_session()
    elif prompt == "/compact":
        chat["messages"] = compact(client, chat["messages"])
    elif prompt == "/plan":
        state["plan"] = not state["plan"]
        print(f"Plan mode {'on' if state['plan'] else 'off'}")
    elif prompt == "/agents":
        print(" ".join(sorted(a.stem for a in CWD.glob(".ottai/agents/*.md"))) or "Run install.py first.")
    elif prompt == "/agent" or prompt.startswith("/agent "):
        name = Path(prompt[7:].strip()).name
        file = CWD / ".ottai" / "agents" / f"{name}.md"
        if name and not file.is_file():
            print("Unknown agent.")
        else:
            state["role"] = file.read_text() if name else ""
            print(f"Agent: {name or 'default'}")
    elif prompt == "/usage":
        print(f"This run: {state['in']:,} input and {state['out']:,} output tokens")
    elif prompt == "/model" or prompt.startswith("/model "):
        core.MODEL = prompt[7:].strip() or core.MODEL
        print(f"Model: {core.MODEL}")
    elif prompt == "/resume" or prompt.startswith("/resume "):
        found, pick = saved_sessions()[:20], prompt[8:].strip()
        if pick.isdigit() and 0 < int(pick) <= len(found):
            chat["session"] = found[int(pick) - 1]
            chat["messages"] = load(chat["session"])
            print(f"Resumed: {title(chat['session'])}")
        else:
            print("\n".join(f"{i}. {f.stem}  {title(f)}" for i, f in enumerate(found, 1)) or "No sessions.")
    elif prompt == "/mcp" or prompt.startswith("/mcp "):
        catalog.command(state, prompt[5:].strip())
    elif prompt == "/memory":
        print(jarvis.recall() or "Nothing remembered yet.")
    elif prompt == "/forget":
        jarvis.MEMORY.unlink(missing_ok=True)
        print("Memory cleared.")
    elif prompt == "/tasks":
        print(background.summary())
    elif prompt == "/undo":
        undo()
    elif prompt == "/commands":
        print(" ".join(f"/{c.stem}" for c in CWD.glob(".ottai/commands/*.md")) or "No custom commands.")
    elif prompt:
        if prompt == "/briefing":
            prompt = ("Give me a short spoken-style briefing: system status, anything you remember that matters today, "
                      "the state of this project, and today's top technology headlines.")
        elif prompt == "/init":
            prompt = "Explore this project, then write OTTAI.md: purpose, layout, how to build and test, conventions."
        elif prompt.startswith("/"):
            name, _, rest = prompt[1:].partition(" ")
            file = CWD / ".ottai" / "commands" / f"{Path(name).name}.md"
            if not file.is_file():
                print("Unknown command.")
                return True
            prompt = file.read_text().replace("$ARGUMENTS", rest)
        turn(client, chat["messages"], prompt)
        if state.get("tokens", 0) > COMPACT_AT:
            chat["messages"] = compact(client, chat["messages"])
        if chat["messages"]:
            SESSIONS.mkdir(parents=True, exist_ok=True)
            (SESSIONS / ".gitignore").write_text("*\n")
            chat["session"].write_text(json.dumps(chat["messages"]))
    return True


def main():
    if not core.MODEL:
        sys.exit("Set OTTAI_MODEL to a model ID")
    client = anthropic.Anthropic() if PROVIDER == "anthropic" else providers.Client(PROVIDER)
    args = sys.argv[1:]
    flags = args[:args.index("-p")] if "-p" in args else args
    state["sandbox"] = "--sandbox" in flags
    state["yes"] = "--yes" in flags
    state["config"] = extras.load_config()
    state["mcp_tools"], state["mcp"] = extras.connect_mcp(state["config"])
    catalog.connect(state, catalog.enabled())
    if "--computer" in flags:
        if state["yes"]:
            sys.exit("--computer cannot be combined with --yes")
        TOOLS.extend(computer.TOOLS)
    messages = []
    session = new_session()
    if "--continue" in flags and saved_sessions():
        session = saved_sessions()[0]
        messages = load(session)
    if "-p" in args:  # one-shot mode
        ok = turn(client, messages, " ".join(args[args.index("-p") + 1:]))
        sys.exit(0 if ok else 1)
    chat = {"messages": messages, "session": session}
    if "--web" in flags:
        from . import web
        web.serve(lambda p: handle(client, chat, p), state, flags)
        return
    if "--tui" in flags:
        from . import tui
        tui.OttaiApp(lambda p: handle(client, chat, p), state, f"Ottai ({core.MODEL})").run()
        return
    print(f"Ottai ({core.MODEL}). /help for commands.")
    while True:
        try:
            prompt = ui.read_prompt(state["plan"], state["role"] and "[agent]")
            while prompt.endswith("\\"):
                prompt = prompt[:-1] + "\n" + ui.ask("... ")
        except (EOFError, KeyboardInterrupt):
            break
        if not handle(client, chat, prompt.strip()):
            break
