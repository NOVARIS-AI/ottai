"""Terminal interface: input history, command completion, colors, spinner."""
import sys
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from rich.console import Console
from rich.syntax import Syntax
from rich.text import Text

console = Console()
COMMANDS = ["/help", "/clear", "/compact", "/plan", "/undo", "/commands", "/agents", "/agent", "/tasks", "/init", "/model", "/usage", "/resume", "/mcp", "/briefing", "/memory", "/forget", "/exit"]
_session = None


def read_prompt(plan, agent):
    global _session
    if not sys.stdin.isatty():
        return input("ottai> ")
    if _session is None:
        _session = PromptSession(
            history=FileHistory(str(Path.home() / ".ottai_history")),
            completer=WordCompleter(COMMANDS, sentence=True))
    label = " ".join(filter(None, ["ottai", agent, "(plan)" if plan else ""]))
    return _session.prompt(f"\n{label}> ")


def ask(question):
    return input(question)


def show(name, detail):
    console.print(Text(f"\n● {name}", style="bold cyan"))
    if "\n--- old\n" in detail:
        path, _, rest = detail.partition("\n--- old\n")
        old, _, new = rest.partition("\n+++ new\n")
        console.print(Text(path))
        for mark, color, body in (("-", "red", old), ("+", "green", new)):
            for line in body.splitlines():
                console.print(Text(f"{mark} {line}", style=color))
    elif name in ("run_command", "run_background"):
        console.print(Syntax(detail, "bash", word_wrap=True))
    elif name == "make_3d":
        console.print(Syntax(detail, "python", word_wrap=True))  # shown in full before approval
    else:
        console.print(Text(detail[:3000] + ("\n… (truncated)" if len(detail) > 3000 else "")))


def info(message, style="dim"):
    console.print(Text(message, style=style))


def spinner(quiet):
    status = console.status("Thinking…")
    if not quiet and console.is_terminal:
        status.start()
    return status
