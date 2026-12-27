#!/usr/bin/env python3
"""Run Ottai from source: installs what is needed, then starts the app.

    python start.py [--reset]
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home() / ".ottai"


def main():
    venv = HOME / "venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Setting up (first run only)...")
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "-q", "--upgrade", str(HERE)], check=True)

    try:
        sys.exit(subprocess.run([str(python), "-m", "ottai.app", *sys.argv[1:]]).returncode)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
