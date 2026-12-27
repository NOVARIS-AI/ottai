"""Assistant extras: long-term memory, reminders and system status."""
import os
import platform
import shutil
import threading
import time
from pathlib import Path

MEMORY = Path.home() / ".ottai" / "memory.md"
notify = lambda message: print(f"\n[reminder] {message}", flush=True)


def recall():
    return MEMORY.read_text()[-8000:] if MEMORY.exists() else ""


def remember(fact):
    MEMORY.parent.mkdir(parents=True, exist_ok=True)
    with MEMORY.open("a") as f:
        f.write(f"- {' '.join(fact.split())}\n")
    return "Remembered."


def remind(minutes, message):
    minutes = float(minutes)
    if not 0 < minutes <= 24 * 60:
        raise ValueError("minutes must be between 0 and 1440")
    timer = threading.Timer(minutes * 60, lambda: notify(message))
    timer.daemon = True
    timer.start()
    return f"Reminder set for {minutes:g} minutes from now. It lasts only while Ottai is running."


def status():
    disk = shutil.disk_usage(Path.cwd())
    lines = [f"Time: {time.strftime('%A %d %B %Y, %H:%M')}",
             f"System: {platform.system()} {platform.release()}, {os.cpu_count()} CPUs",
             f"Disk free: {disk.free / 1e9:.0f} of {disk.total / 1e9:.0f} GB"]
    try:
        import psutil
        lines.append(f"CPU: {psutil.cpu_percent(0.2)}%, memory: {psutil.virtual_memory().percent}%")
        battery = psutil.sensors_battery()
        if battery:
            lines.append(f"Battery: {battery.percent:.0f}%{' charging' if battery.power_plugged else ''}")
    except ImportError:
        pass
    return "\n".join(lines)
