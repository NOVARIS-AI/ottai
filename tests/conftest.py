import contextlib
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

# Isolate the home and working folders before Ottai is imported.
_home, _work = tempfile.mkdtemp(), tempfile.mkdtemp()
os.environ.update(HOME=_home, USERPROFILE=_home, no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
os.environ.pop("OTTAI_PROVIDER", None)

import pytest  # noqa: E402


def pytest_sessionstart(session):
    os.chdir(_work)  # before the test modules import Ottai, which records the folder


def use(name, **args):
    return NS(type="tool_use", id=f"id-{name}", name=name, input=args)


def text(value):
    return NS(type="text", text=value)


def fake_client(replies):
    @contextlib.contextmanager
    def stream(**kwargs):
        content = replies.pop(0)
        message = NS(content=content, stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1))
        yield NS(text_stream=[b.text for b in content if b.type == "text"], get_final_message=lambda: message)

    return NS(messages=NS(stream=stream))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    from ottai import core, ui

    monkeypatch.setattr(ui, "ask", lambda question: "y")
    core.state.update(plan=False, always=set(), config={}, undo=[], yes=False, sandbox=False, cancel=False)
