#!/usr/bin/env python3
"""Install agents and skills into ./.ottai from git repos (URL or local folder)."""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULTS = ["https://github.com/msitarzewski/agency-agents", "https://github.com/anthropics/skills"]


def install(repo, temp):
    source = Path(repo)
    if not source.is_dir():
        source = Path(temp) / repo.rstrip("/").split("/")[-1]
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--", repo, str(source)], check=True)
    skills = agents = 0
    for file in source.rglob("SKILL.md"):
        folder = file.parent
        license_file = folder / "LICENSE.txt"
        if license_file.exists() and "Apache License" not in license_file.read_text(errors="ignore"):
            print(f"Skipped {folder.name}: restricted license")
            continue
        shutil.copytree(folder, Path(".ottai/skills") / folder.name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git"), symlinks=True)
        skills += 1
    for file in source.rglob("*.md"):
        if file.name == "SKILL.md" or any(p in ("skills", "integrations", "examples") for p in file.relative_to(source).parts):
            continue
        text = file.read_text(errors="ignore")
        if file.is_symlink() or not re.match(r"---\n.*?^name:.*?^description:", text, re.S | re.M):
            continue
        Path(".ottai/agents").mkdir(parents=True, exist_ok=True)
        shutil.copy(file, Path(".ottai/agents") / file.name)
        agents += 1
    print(f"{repo}: {agents} agents, {skills} skills")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        for repo in sys.argv[1:] or DEFAULTS:
            install(repo, temp)
