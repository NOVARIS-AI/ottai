#!/usr/bin/env python3
"""One-command setup: installs what is needed, asks for a key once, starts the web app.

    python start.py [project-folder]
"""
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home() / ".ottai"
ENV = HOME / "env.json"
KEYS = {"anthropic": "ANTHROPIC_API_KEY", "xai": "XAI_API_KEY", "gemini": "GEMINI_API_KEY"}


def main():
    venv = HOME / "venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Setting up (first run only)...")
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "-q", "-r", str(HERE / "requirements.txt")], check=True)

    settings = json.loads(ENV.read_text()) if ENV.exists() else {}
    if not settings:
        provider = input("Model provider (anthropic / xai / gemini) [anthropic]: ").strip() or "anthropic"
        if provider not in KEYS:
            sys.exit("Unknown provider")
        key = getpass.getpass(f"Paste your {KEYS[provider]} (hidden): ").strip()
        settings = {"OTTAI_PROVIDER": provider, KEYS[provider]: key}
        with open(os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(settings, f)

    folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / "ottai-workspace")
    folder.mkdir(parents=True, exist_ok=True)
    print(f"Working folder: {folder}")
    command = [str(python), str(HERE / "ottai.py"), "--web", "--lan"]
    try:
        sys.exit(subprocess.run(command, cwd=folder, env={**os.environ, **settings}).returncode)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
