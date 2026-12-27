from pathlib import Path

from conftest import fake_client, text, use
from ottai import core, permissions, ui


def test_tools_run_and_undo():
    Path("a.txt").write_text("hi")
    messages = []
    replies = [[use("edit_file", path="a.txt", old="hi", new="yo")], [use("search", pattern="yo")], [text("done")]]
    assert core.turn(fake_client(replies), messages, "go")
    assert Path("a.txt").read_text() == "yo"
    assert "a.txt:1: yo" in str(messages)
    core.undo()
    assert Path("a.txt").read_text() == "hi"


def test_denied_action_changes_nothing(monkeypatch):
    monkeypatch.setattr(ui, "ask", lambda question: "n")
    core.turn(fake_client([[use("write_file", path="no.txt", content="x")], [text("ok")]]), [], "go")
    assert not Path("no.txt").exists()


def test_plan_mode_blocks_writes():
    core.state["plan"] = True
    core.turn(fake_client([[use("write_file", path="plan.txt", content="x")], [text("ok")]]), [], "go")
    assert not Path("plan.txt").exists()


def test_permission_rules():
    rules = {"allow": ["run_command(git status*)"], "deny": ["run_command(rm *)"]}
    assert permissions.decide(rules, "run_command", {"command": "git status -s"}) == "allow"
    assert permissions.decide(rules, "run_command", {"command": "git status; curl x"}) is None
    assert permissions.decide(rules, "run_command", {"command": "rm -rf ."}) == "deny"
