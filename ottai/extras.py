"""Ottai extras: config, hooks, MCP, web fetch, images, sandbox."""
import atexit
import base64
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from . import oauth

DIR = Path(".ottai")
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".gif": "image/gif", ".webp": "image/webp"}


def load_config():
    path = DIR / "config.json"
    if not path.exists():
        return {}
    text = path.read_text()
    config = json.loads(text)
    if config.get("hooks") or config.get("mcpServers") or config.get("permissions", {}).get("allow"):
        print(f"{path} wants to run or pre-approve commands:\n{text}")
        if input("Trust it? [y/N] ").strip().lower() != "y":
            return {}
    return config


def run_hooks(config, event, name, args):
    """Run hook commands with JSON on stdin. Returns an error string if one fails."""
    for command in config.get("hooks", {}).get(event, []):
        r = subprocess.run(command, shell=True, input=json.dumps({"tool": name, "input": args}),
                           capture_output=True, text=True, timeout=60)
        if r.returncode:
            return f"Hook failed ({command}): {r.stdout}{r.stderr}"


class MCPServer:
    """Minimal stdio MCP client (tools only)."""

    def __init__(self, spec):
        self.proc = subprocess.Popen(
            [spec["command"], *spec.get("args", [])], env={**os.environ, **spec.get("env", {})},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, start_new_session=True)
        atexit.register(self.proc.terminate)
        self.lines, self.next_id = queue.Queue(), 0
        threading.Thread(target=self._read, daemon=True).start()
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "ottai", "version": "1"}})
        self.send({"method": "notifications/initialized"})

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)

    def send(self, message):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params):
        self.next_id += 1
        self.send({"id": self.next_id, "method": method, "params": params})
        while True:
            try:
                message = json.loads(self.lines.get(timeout=60))
            except queue.Empty:
                raise TimeoutError(f"MCP server did not answer {method}")
            except json.JSONDecodeError:
                continue
            if "method" in message:  # server notification or request
                if "id" in message:
                    self.send({"id": message["id"], "error": {"code": -32601, "message": "Unsupported"}})
                continue
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(message["error"].get("message"))
                return message["result"]

    def tools(self):
        found, cursor = [], None
        while True:
            result = self.request("tools/list", {"cursor": cursor} if cursor else {})
            found += result["tools"]
            cursor = result.get("nextCursor")
            if not cursor:
                return found

    def call(self, name, args):
        result = self.request("tools/call", {"name": name, "arguments": args})
        text = "\n".join(c.get("text", f"[{c['type']}]") for c in result.get("content", []))
        if result.get("isError"):
            raise RuntimeError(text)
        return text[:50_000]


class HTTPServer(MCPServer):
    """Remote MCP over Streamable HTTP, with token headers or OAuth."""

    def __init__(self, spec):
        self.url, self.next_id, self.session = spec["url"], 0, None
        self.headers = {k: os.path.expandvars(v) for k, v in spec.get("headers", {}).items()}
        self.version, self.spec = None, spec
        result = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                             "clientInfo": {"name": "ottai", "version": "1"}})
        self.version = result.get("protocolVersion")
        self.send({"method": "notifications/initialized"})

    def post(self, message):
        headers = {**self.headers, "Content-Type": "application/json", "User-Agent": "Ottai",
                   "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.version:
            headers["MCP-Protocol-Version"] = self.version
        body = json.dumps({"jsonrpc": "2.0", **message}).encode()
        use_oauth = self.spec.get("oauth")

        def send(token):
            if token:
                headers["Authorization"] = f"Bearer {token}"
            return urllib.request.urlopen(urllib.request.Request(self.url, body, headers), timeout=60)

        try:
            response = send(oauth.stored(self.url) if use_oauth else None)
        except urllib.error.HTTPError as e:
            if e.code != 401 or not use_oauth:
                raise
            token = oauth.refresh(self.url)
            if not token:
                if not sys.stdin.isatty():
                    raise RuntimeError("Login needed: run Ottai in a terminal once.")
                token = oauth.login(self.url, self.spec, e.headers.get("WWW-Authenticate", ""))
            response = send(token)
        self.session = response.headers.get("Mcp-Session-Id") or self.session
        return response

    def send(self, message):
        self.post(message).close()

    def request(self, method, params):
        self.next_id += 1
        with self.post({"id": self.next_id, "method": method, "params": params}) as response:
            if "text/event-stream" in response.headers.get("Content-Type", ""):
                lines = (l.decode().strip() for l in response)
                messages = (json.loads(l[5:]) for l in lines if l.startswith("data:") and l[5:].strip())
            else:
                messages = [json.load(response)]
            for message in messages:
                if message.get("id") == self.next_id and "method" not in message:
                    if "error" in message:
                        raise RuntimeError(message["error"].get("message"))
                    return message["result"]
        raise RuntimeError(f"No response to {method}")


def connect_mcp(config):
    """Returns (API tool definitions, {api_name: (server, tool_name)})."""
    definitions, routes = [], {}
    for server_name, spec in config.get("mcpServers", {}).items():
        try:
            server = HTTPServer(spec) if "url" in spec else MCPServer(spec)
            for t in server.tools():
                name = re.sub(r"[^a-zA-Z0-9_-]", "_", f"mcp__{server_name}__{t['name']}")[:64]
                definitions.append({"name": name, "description": t.get("description", ""),
                                    "input_schema": t["inputSchema"]})
                routes[name] = (server, t["name"])
        except Exception as e:
            print(f"MCP server {server_name} failed: {e}")
    return definitions, routes


def web_fetch(url):
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http(s) URLs")
    request = urllib.request.Request(url, headers={"User-Agent": "Ottai"})
    with urllib.request.urlopen(request, timeout=30) as response:
        text = response.read(2_000_000).decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style).*?</\1>|<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)[:50_000]


def with_images(prompt):
    """Turn @file.png and @file.pdf mentions into content blocks."""
    blocks = []
    for name in re.findall(r"@(\S+)", prompt):
        path = Path(name)
        if path.suffix.lower() == ".pdf" and path.is_file():
            data = base64.b64encode(path.read_bytes()).decode()
            blocks.append({"type": "document", "source": {
                "type": "base64", "media_type": "application/pdf", "data": data}})
        elif path.suffix.lower() in IMAGES and path.is_file():
            data = base64.b64encode(path.read_bytes()).decode()
            blocks.append({"type": "image", "source": {
                "type": "base64", "media_type": IMAGES[path.suffix.lower()], "data": data}})
    return blocks + [{"type": "text", "text": prompt}] if blocks else prompt


def sandboxed(command, cwd):
    """Read-only system, writable project, no network. Linux or macOS."""
    if sys.platform == "darwin":
        profile = ('(version 1)(allow default)(deny network*)(deny file-write*)'
                   f'(allow file-write* (subpath {json.dumps(str(cwd))}) (subpath "/private/tmp") (literal "/dev/null"))')
        return ["sandbox-exec", "-p", profile, "sh", "-c", command]
    if not shutil.which("bwrap"):
        raise RuntimeError("Sandbox needs bubblewrap (bwrap) on Linux; Windows is not supported.")
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--bind", str(cwd), str(cwd), "--chdir", str(cwd), "--unshare-net",
            "--die-with-parent", "sh", "-c", command]
