"""OAuth login for remote MCP servers (authorization code with PKCE)."""
import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

STORE = Path.home() / ".ottai" / "tokens.json"


def safe(url):
    parts = urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")):
        raise ValueError(f"OAuth needs https: {url}")
    return url


def fetch(url, data=None, form=False):
    headers = {"Accept": "application/json", "User-Agent": "Ottai"}
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        data = (urlencode(data) if form else json.dumps(data)).encode()
    with urllib.request.urlopen(urllib.request.Request(safe(url), data, headers), timeout=30) as r:
        return json.load(r)


def first(urls):
    for url in urls:
        try:
            return fetch(url)
        except (urllib.error.URLError, ValueError):
            continue
    return {}


def well_known(url, name):
    parts = urlsplit(url)
    origin, path = f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")
    return [f"{origin}/.well-known/{name}{path}", f"{origin}/.well-known/{name}"]


def discover(url, challenge):
    found = re.search(r'resource_metadata="([^"]+)"', challenge)
    resource = first([found.group(1)] if found else well_known(url, "oauth-protected-resource"))
    parts = urlsplit(url)
    issuer = (resource.get("authorization_servers") or [f"{parts.scheme}://{parts.netloc}"])[0]
    server = first(well_known(issuer, "oauth-authorization-server")
                   + well_known(issuer, "openid-configuration")
                   + [issuer.rstrip("/") + "/.well-known/openid-configuration"])
    if "authorization_endpoint" not in server:
        raise RuntimeError("This server does not describe an OAuth login.")
    return resource, server


def load():
    return json.loads(STORE.read_text()) if STORE.exists() else {}


def save(url, entry):
    tokens = load()
    tokens[url] = entry
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(STORE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(tokens, f)


def stored(url):
    return load().get(url, {}).get("access_token")


def keep(url, entry, reply):
    entry.update(access_token=reply["access_token"],
                 refresh_token=reply.get("refresh_token") or entry.get("refresh_token"))
    save(url, entry)
    return entry["access_token"]


def refresh(url):
    entry = load().get(url, {})
    if not entry.get("refresh_token"):
        return None
    try:
        reply = fetch(entry["token_endpoint"], {
            "grant_type": "refresh_token", "refresh_token": entry["refresh_token"],
            "client_id": entry["client_id"], "resource": url}, form=True)
    except urllib.error.HTTPError:
        return None
    return keep(url, entry, reply)


def login(url, spec, challenge="", open_browser=webbrowser.open):
    resource, server = discover(url, challenge)
    result, state = {}, secrets.token_urlsafe(24)

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            query = parse_qs(urlsplit(self.path).query)
            if query.get("state") == [state]:
                result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"You can close this tab and return to Ottai.")

    listener = HTTPServer(("127.0.0.1", spec.get("callback_port", 0)), Callback)
    redirect = f"http://127.0.0.1:{listener.server_port}/callback"
    client_id = spec.get("client_id")
    if not client_id:
        client_id = fetch(server["registration_endpoint"], {
            "client_name": "Ottai", "redirect_uris": [redirect], "response_types": ["code"],
            "grant_types": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_method": "none"})["client_id"]
    verifier = secrets.token_urlsafe(48)
    challenge_code = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state,
              "code_challenge": challenge_code, "code_challenge_method": "S256", "resource": url}
    scope = spec.get("scope") or " ".join(resource.get("scopes_supported", []))
    if scope:
        params["scope"] = scope
    endpoint = safe(server["authorization_endpoint"])
    link = endpoint + ("&" if "?" in endpoint else "?") + urlencode(params)
    print(f"Log in to {url} in your browser:\n{link}")
    open_browser(link)
    listener.timeout = 1
    deadline = time.time() + 180
    while not result and time.time() < deadline:
        listener.handle_request()
    listener.server_close()
    if "code" not in result:
        raise RuntimeError(result.get("error", "Login timed out."))
    reply = fetch(server["token_endpoint"], {
        "grant_type": "authorization_code", "code": result["code"], "redirect_uri": redirect,
        "client_id": client_id, "code_verifier": verifier, "resource": url}, form=True)
    return keep(url, {"client_id": client_id, "token_endpoint": server["token_endpoint"]}, reply)
