"""Background shell tasks."""
import atexit
import os
import signal
import subprocess
import tempfile

tasks = {}


def clean_env():
    """Environment for shell commands, without the model API keys."""
    hidden = ("ANTHROPIC_API_KEY", "XAI_API_KEY", "OPENROUTER_API_KEY")
    return {k: v for k, v in os.environ.items() if k not in hidden}


def start(command, shell):
    log = tempfile.NamedTemporaryFile(prefix="ottai-", suffix=".log", delete=False)
    proc = subprocess.Popen(command, shell=shell, env=clean_env(), stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    task_id = str(len(tasks) + 1)
    tasks[task_id] = (proc, log.name, command)
    return f"Started background task {task_id}"


def check(task_id):
    proc, log, _ = tasks[task_id]
    status = "running" if proc.poll() is None else f"exited {proc.returncode}"
    with open(log, "rb") as f:
        f.seek(max(0, os.path.getsize(log) - 20_000))
        return f"{status}\n{f.read().decode('utf-8', 'replace')}"


def stop(task_id):
    proc = tasks[task_id][0]
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (AttributeError, ProcessLookupError):  # no killpg on Windows
            proc.terminate()
    return f"Stopped task {task_id}"


def summary():
    return "\n".join(f"{i}: {'running' if p.poll() is None else 'done'}  {c if isinstance(c, str) else c[-1]}"
                     for i, (p, _, c) in tasks.items()) or "No background tasks."


atexit.register(lambda: [stop(i) for i in list(tasks)])
