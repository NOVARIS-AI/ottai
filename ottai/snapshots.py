"""Undo support for any file change, using a private git repo in .ottai/shadow."""
import shutil
import subprocess
from pathlib import Path

CWD = Path.cwd().resolve()
SHADOW = CWD / ".ottai" / "shadow"
enabled = bool(shutil.which("git")) and CWD not in (Path.home().resolve(), Path(CWD.anchor))


def git(*args):
    return subprocess.run(
        ["git", f"--git-dir={SHADOW}", f"--work-tree={CWD}", "-c", "core.autocrlf=false", *args],
        cwd=CWD, capture_output=True, check=True, timeout=120).stdout.decode("utf-8", "surrogateescape")


def take():
    """Record the working folder. Returns a tree ID, or None if unavailable."""
    if not enabled:
        return None
    try:
        if not (SHADOW / "HEAD").exists():
            SHADOW.mkdir(parents=True, exist_ok=True)
            git("init", "-q")
            (SHADOW / ".gitignore").write_text("*\n")
            (SHADOW / "info").mkdir(exist_ok=True)
            (SHADOW / "info" / "exclude").write_text(".ottai/\n.env*\nnode_modules/\nvenv/\n__pycache__/\n")
        git("add", "-A")
        return git("write-tree").strip()
    except (subprocess.SubprocessError, OSError):
        return None


def changes(old, new):
    """{path: status} between two trees."""
    parts = git("diff", "--name-status", "--no-renames", "-z", old, new).split("\0")
    return {path: status for status, path in zip(parts[::2], parts[1::2])}


def restore(before, after):
    """Revert what changed between two trees. Returns the paths it handled."""
    changed = changes(before, after)
    edited_since = changes(after, take())
    for path, status in changed.items():
        if path in edited_since:
            print(f"Kept {path}: changed again after that task")
            continue
        if status == "A":
            (CWD / path).unlink(missing_ok=True)
        else:
            git("checkout", before, "--", f":(literal){path}")
        print(f"Restored {path}")
    return {CWD / path for path in changed}
