import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ottai import web


@pytest.fixture
def base():
    session = web.Session(lambda prompt: print("reply to " + prompt), {})
    httpd = web.server(session, "127.0.0.1", 0, "secret")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def get(url, token="secret", body=None):
    data = None if body is None else json.dumps({"text": body}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data, {"X-Token": token}), timeout=5) as r:
        return r.read(), r.headers


def test_requires_token(base):
    for path in ("/events?0", "/model/x.glb"):
        with pytest.raises(urllib.error.HTTPError) as error:
            get(base + path, token="wrong")
        assert error.value.code == 403


def test_lockout_after_wrong_tokens(base):
    for _ in range(20):
        with pytest.raises(urllib.error.HTTPError):
            get(base + "/events?0", token="wrong")
    with pytest.raises(urllib.error.HTTPError):
        get(base + "/events?0")


def test_task_and_models(base):
    page, headers = get(base + "/")
    assert b"model-viewer" in page and "frame-ancestors" in headers["Content-Security-Policy"]
    Path("models").mkdir(exist_ok=True)
    Path("models/a.glb").write_bytes(b"glTF")
    assert get(base + "/model/a.glb")[0] == b"glTF"
    get(base + "/send", body="hello")
    for _ in range(100):
        events = json.loads(get(base + "/events?0")[0])
        if not events["busy"] and "reply to hello" in events["text"]:
            break
        time.sleep(0.02)
    assert "reply to hello" in events["text"] and any(m["name"] == "a.glb" for m in events["models"])

def test_model_path_cannot_escape(base):
    Path("secret.txt").write_text("s")
    with pytest.raises(urllib.error.HTTPError) as error:
        get(base + "/model/../secret.txt")
    assert error.value.code == 404
