"""Full-screen interface (--tui). The agent runs in a worker thread."""
import contextlib
import io
import queue

from rich.console import Console
from rich.text import Text
from textual.app import App
from textual.binding import Binding
from textual.widgets import Footer, Input, RichLog, Static

from . import ui


class Writer(io.TextIOBase):
    """Collects printed text and sends whole lines to the log."""

    def __init__(self, emit):
        self.emit, self.buffer = emit, ""

    def write(self, text):
        self.buffer += text
        *lines, self.buffer = self.buffer.split("\n")
        for line in lines:
            self.emit(line)
        return len(text)

    def drain(self):
        if self.buffer:
            self.write("\n")


class OttaiApp(App):
    CSS = "RichLog { height: 1fr; } #status { height: 1; color: $text-muted; }"
    BINDINGS = [Binding("escape", "stop", "Stop task"), Binding("ctrl+q", "quit_app", "Quit")]

    def __init__(self, handle, state, title):
        super().__init__()
        self.handle, self.state, self.heading = handle, state, title
        self.busy, self.asking, self.answers = False, False, queue.Queue()

    def compose(self):
        yield RichLog(wrap=True, id="log")
        yield Static("Ready", id="status")
        yield Input(placeholder="Task or /help", id="input")
        yield Footer()

    def on_mount(self):
        self.title = self.heading
        self.query_one(Input).focus()
        self.write_line(f"{self.heading}. /help for commands.")

    def write_line(self, line):
        self.query_one(RichLog).write(Text.from_ansi(line))

    def status(self, message):
        self.query_one("#status", Static).update(message)

    def ask(self, question):  # called from the worker thread
        self.asking = True
        self.call_from_thread(self.status, question)
        answer = self.answers.get()
        self.asking = False
        self.call_from_thread(self.status, "Working… (Esc stops)")
        return answer

    def on_input_submitted(self, event):
        text = event.value.strip()
        if self.asking:
            event.input.value = ""
            self.answers.put(text)
        elif text and not self.busy:
            event.input.value = ""
            self.busy = True
            self.write_line(f"\n> {text}")
            self.status("Working… (Esc stops)")
            self.run_worker(lambda: self.work(text), thread=True)

    def work(self, text):
        writer = Writer(lambda line: self.call_from_thread(self.write_line, line))
        old = ui.console, ui.ask, ui.spinner
        ui.console = Console(file=writer, force_terminal=True, width=max(self.size.width - 4, 20))
        ui.ask = self.ask
        ui.spinner = lambda quiet: type("Idle", (), {"stop": lambda self: None})()
        keep_going = True
        try:
            with contextlib.redirect_stdout(writer):
                keep_going = self.handle(text)
        except Exception as e:
            writer.write(f"Error: {e}\n")
        finally:
            writer.drain()
            ui.console, ui.ask, ui.spinner = old
            self.busy = False
        self.call_from_thread(self.status, "Ready")
        if keep_going is False:
            self.call_from_thread(self.exit)

    def action_stop(self):
        if self.busy:
            self.state["cancel"] = True
            if self.asking:
                self.answers.put("n")

    def action_quit_app(self):
        self.action_stop()
        self.exit()
