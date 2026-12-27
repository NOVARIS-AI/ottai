"""Web interface (--web) with voice, usable from a phone or another computer."""
import contextlib
import io
import json
import os
import queue
import secrets
import socket
import ssl
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from rich.console import Console

from . import jarvis, media
from . import ui

PAGE = (Path(__file__).parent / "web.html").read_bytes()
VIEWER = Path(__file__).parent / "vendor" / "model-viewer.min.js"
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' blob:; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src blob:; connect-src 'self' blob: data:; "
       "worker-src blob:; frame-ancestors 'none'; base-uri 'none'")
TOKEN_FILE = Path.home() / ".ottai" / "web_token"


def token():
    if not TOKEN_FILE.exists():
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(24))
    return TOKEN_FILE.read_text().strip()


class Session(io.TextIOBase):
    """Collects the agent's output and relays questions to the browser."""

    def __init__(self, handle, state):
        self.handle, self.state = handle, state
        self.text, self.busy, self.question = "", False, None
        self.alerts, self.wake = [], 0
        self.answers, self.lock = queue.Queue(), threading.Lock()

    def write(self, text):
        with self.lock:
            self.text += text
        return len(text)

    def ask(self, question):
        self.question = question
        answer = self.answers.get()
        self.question = None
        return answer

    def alert(self, message):
        with self.lock:
            self.alerts.append(message)
            self.text += f"\n[reminder] {message}\n"

    def send(self, prompt):
        with self.lock:
            if self.busy:
                return
            self.busy = True
        self.write(f"\n> {prompt}\n")
        threading.Thread(target=self.work, args=(prompt,), daemon=True).start()

    def work(self, prompt):
        old = ui.console, ui.ask, ui.spinner
        ui.console = Console(file=self, width=80, force_terminal=False)
        ui.ask = self.ask
        ui.spinner = lambda quiet: type("Idle", (), {"stop": lambda self: None})()
        try:
            with contextlib.redirect_stdout(self):
                self.handle(prompt)
        except Exception as e:
            self.write(f"Error: {e}\n")
        finally:
            ui.console, ui.ask, ui.spinner = old
            self.busy = False

    def stop(self):
        if self.busy:
            self.state["cancel"] = True
            if self.question:
                self.answers.put("n")


def server(session, host, port, secret):
    failures = {}  # address: times of recent wrong tokens
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            address, now = self.client_address[0], time.time()
            recent = [t for t in failures.get(address, []) if now - t < 60]
            given = self.headers.get("X-Token", "")
            ok = len(recent) < 20 and secrets.compare_digest(given.encode(), secret.encode())
            if not ok:
                recent.append(now)
            failures[address] = recent[-20:]
            return ok

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/":
                return self.reply(200, PAGE, "text/html; charset=utf-8")
            if path == "/viewer.js":
                return self.reply(200, VIEWER.read_bytes(), "text/javascript")
            if path.startswith("/model/") and self.authorized():
                name = path[len("/model/"):]
                if any(m["name"] == name for m in media.listing(Path.cwd())):
                    folder, kind = ("videos", "video/mp4") if name.endswith(".mp4") else ("models", "model/gltf-binary")
                    return self.reply(200, (Path.cwd() / folder / name).read_bytes(), kind)
                return self.reply(404, b"{}")
            if path != "/events" or not self.authorized():
                return self.reply(403, b"{}")
            text_from, _, alerts_from = query.partition(".")
            after = int(text_from) if text_from.isdigit() else 0
            seen = int(alerts_from) if alerts_from.isdigit() else 0
            with session.lock:
                data = {"text": session.text[after:], "next": len(session.text),
                        "busy": session.busy, "question": session.question, "wake": session.wake,
                        "models": media.listing(Path.cwd()),
                        "alerts": session.alerts[seen:], "alert_count": len(session.alerts)}
            self.reply(200, json.dumps(data).encode())

        def do_POST(self):
            if not self.authorized():
                return self.reply(403, b"{}")
            size = int(self.headers.get("Content-Length") or 0)
            if size > 100_000:
                return self.reply(413, b"{}")
            text = str(json.loads(self.rfile.read(size) or b"{}").get("text", "")).strip()
            if self.path == "/send" and text:
                session.send(text)
            elif self.path == "/answer" and session.question:
                session.answers.put(text)
            elif self.path == "/stop":
                session.stop()
            self.reply(200, b"{}")

    return ThreadingHTTPServer((host, port), Handler)


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing; picks the outgoing interface
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def hotkey(session):
    """Ctrl+Space anywhere on this computer makes the open web page start listening."""
    try:
        from pynput import keyboard

        def wake():
            session.wake += 1

        keyboard.GlobalHotKeys({"<ctrl>+<space>": wake}).start()
        print("Ctrl+Space starts voice input while the web page is open.")
    except Exception as e:  # not installed, or no desktop session
        print(f"Global hotkey unavailable: {e}")


def serve(handle, state, flags):
    def option(name, default=None):
        return flags[flags.index(name) + 1] if name in flags else default

    host = "0.0.0.0" if "--lan" in flags else "127.0.0.1"
    if "--new-token" in flags:  # disconnects devices that have the old link
        TOKEN_FILE.unlink(missing_ok=True)
    secret = token()
    session = Session(handle, state)
    jarvis.notify = session.alert
    if "--computer" in flags:
        hotkey(session)
    httpd = server(session, host, int(option("--port", 8765)), secret)
    scheme = "http"
    if option("--cert"):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(option("--cert"), option("--key"))
        httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        scheme = "https"
    shown = lan_address() if "--lan" in flags else "127.0.0.1"
    link = f"{scheme}://{shown}:{httpd.server_port}/#{secret}"
    print(f"Open {link}\nKeep this link private. Ctrl+C quits.")
    if "--lan" in flags:
        try:
            import segno
            print("Scan with your phone:")
            segno.make(link).terminal(compact=True)
        except Exception:  # a console that cannot draw the code still has the link
            pass
    if "--open" in flags:
        webbrowser.open(f"{scheme}://127.0.0.1:{httpd.server_port}/#{secret}")
    if "--lan" in flags and scheme == "http":
        print("Plain HTTP: use only on a network you trust. Phone microphones need HTTPS.")
    with contextlib.suppress(KeyboardInterrupt):
        httpd.serve_forever()
