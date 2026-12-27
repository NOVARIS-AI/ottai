import json
import struct
from pathlib import Path

import pytest

from ottai import app, media


def test_shapes_make_a_valid_glb(tmp_path):
    shapes = [{"type": kind, "color": "#ff0000"} for kind in ("box", "sphere", "cylinder", "cone")]
    media.make_shapes(tmp_path, "a.glb", json.dumps(shapes))
    data = (tmp_path / "models" / "a.glb").read_bytes()
    assert data[:4] == b"glTF" and struct.unpack("<I", data[8:12])[0] == len(data)


def test_video(tmp_path):
    media.make_video(tmp_path, "a.mp4", '[{"text": "hello world", "seconds": 1}]')
    assert b"ftyp" in (tmp_path / "videos" / "a.mp4").read_bytes()[:16]


def test_media_stays_in_the_folder(tmp_path):
    with pytest.raises(ValueError):
        media.make_video(tmp_path, "../a.mp4", '[{"text": "x"}]')
    with pytest.raises(ValueError):
        media.make_video(tmp_path, "a.mp4", '[{"image": "/etc/hostname"}]')


def test_setup_form():
    saved = app.parse_form("provider=gemini&key=abc&lan=on")
    assert saved == {"OTTAI_PROVIDER": "gemini", "GEMINI_API_KEY": "abc", "lan": True, "computer": False}
    with pytest.raises(ValueError):
        app.parse_form("provider=other&key=abc")


def test_ai_video_downloads_from_google_only(tmp_path, monkeypatch):
    import io

    monkeypatch.setenv("GEMINI_API_KEY", "k")
    step = {"type": "model_output", "content": [{"type": "video", "uri": "https://elsewhere.example/v1/files/abc123:download"}]}
    replies = [{"steps": [step]}, {"state": "ACTIVE"}]
    urls = []

    def fake(url, body=None):
        urls.append(url)
        return io.BytesIO(json.dumps(replies.pop(0)).encode() if replies else b"mp4")

    monkeypatch.setattr(media, "api", fake)
    media.generate_video(tmp_path, "v.mp4", "a marble")
    assert (tmp_path / "videos" / "v.mp4").read_bytes() == b"mp4"
    assert all(url.startswith(media.API) for url in urls)
