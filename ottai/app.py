"""The desktop app: first-run setup in the browser, then the web interface."""
import json
import os
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

HOME = Path.home() / ".ottai"
SETTINGS = HOME / "env.json"
KEYS = {"anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY", "xai": "XAI_API_KEY"}

FORM = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Set up Ottai</title>
<style>body{font-family:system-ui;background:#04121a;color:#d6faff;max-width:420px;margin:40px auto;padding:0 16px}
input,select,button{width:100%;box-sizing:border-box;padding:10px;margin:6px 0 16px;font-size:16px}
input[type=checkbox]{width:auto;margin:0 8px 12px 0}</style>
<h1>Set up Ottai</h1><form method="post">
<label>AI provider<select name="provider"><option value="anthropic">Claude</option>
<option value="gemini">Gemini (also AI video)</option><option value="xai">Grok</option></select></label>
<label>API key<input type="password" name="key" required autocomplete="off"></label>
<label><input type="checkbox" name="lan">Allow my phone (trusted Wi-Fi only)</label><br>
<label><input type="checkbox" name="computer">Allow screen, mouse and keyboard control (asks first)</label><br>
<button>Start Ottai</button></form>"""


def parse_form(body):
    """Turn the submitted form into saved settings."""
    form = {k: v[0] for k, v in parse_qs(body).items()}
    provider, key = form.get("provider"), form.get("key", "").strip()
    if provider not in KEYS or not key:
        raise ValueError("Choose a provider and paste its key")
    return {"OTTAI_PROVIDER": provider, KEYS[provider]: key,
            "lan": "lan" in form, "computer": "computer" in form}


def setup():
    """Serve the form to this computer only and return what was submitted."""
    path, result = "/" + secrets.token_urlsafe(16), {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def page(self, code, text):
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            self.page(200, FORM) if self.path == path else self.page(404, "Not found")

        def do_POST(self):
            if self.path != path:
                return self.page(404, "Not found")
            try:
                result.update(parse_form(self.rfile.read(min(int(self.headers["Content-Length"]), 10_000)).decode()))
            except ValueError as e:
                return self.page(400, str(e))
            self.page(200, "<p>Saved. Ottai is opening in a new tab; you can close this one.</p>")

    server = HTTPServer(("127.0.0.1", 0), Handler)
    link = f"http://127.0.0.1:{server.server_port}{path}"
    print(f"Finish setup in your browser: {link}")
    webbrowser.open(link)
    while not result:
        server.handle_request()
    server.server_close()
    HOME.mkdir(parents=True, exist_ok=True)
    with open(os.open(SETTINGS, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(result, f)
    return result


def selftest():
    """Used by the release build to check that the packaged app works."""
    import tempfile
    import threading
    import urllib.request

    from . import media, web

    folder = Path(tempfile.mkdtemp())
    media.make_shapes(folder, "a.glb", '[{"type": "sphere"}]')
    media.make_video(folder, "a.mp4", '[{"text": "Ottai", "seconds": 1}]')
    assert (folder / "videos" / "a.mp4").stat().st_size > 1000
    server = web.server(web.Session(lambda p: None, {}), "127.0.0.1", 0, "t")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for path in ("/", "/viewer.js"):
        assert urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}").read()
    from . import cli  # noqa: F401  (every module the app needs can be imported)
    print("selftest passed")


def main():
    if sys.argv[1:2] == ["--marker"]:  # on-screen pointer, run as a separate process
        from .computer import MARKER
        sys.argv = ["-c", *sys.argv[2:]]
        return exec(MARKER, {})
    if "--selftest" in sys.argv:
        return selftest()
    if "--reset" in sys.argv:
        SETTINGS.unlink(missing_ok=True)
    settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else setup()
    lan, computer = settings.pop("lan", True), settings.pop("computer", False)
    os.environ.update(settings)  # before Ottai is imported: it reads the provider then

    workspace = Path.home() / "ottai-workspace"
    workspace.mkdir(exist_ok=True)
    os.chdir(workspace)
    print(f"Ottai works in {workspace}. Close this window to quit.")
    sys.argv = ["ottai", "--web", "--open"] + ["--lan"] * lan + ["--computer"] * computer
    from .cli import main as run
    run()


if __name__ == "__main__":
    main()
