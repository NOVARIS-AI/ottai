"""Built-in 3D shapes and slideshow video, plus AI video through the Gemini API."""
import base64
import json
import math
import os
import re
import struct
import time
import urllib.request
from pathlib import Path

VIDEO_MODEL = os.getenv("OTTAI_VIDEO_MODEL", "gemini-omni-1.1-flash")
API = "https://generativelanguage.googleapis.com/v1beta"


def target(cwd, folder, name, suffix):
    if not re.fullmatch(rf"[\w-]+\.{suffix}", name):
        raise ValueError(f"name must be letters, digits, - or _ ending in .{suffix}")
    (cwd / folder).mkdir(exist_ok=True)
    path = cwd / folder / name
    if path.is_symlink():
        raise ValueError("Refusing to overwrite a link")
    return path


def rgb(color):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"Colors look like #38e8ff, not {color}")
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


def triangles(kind, n=32):
    """Triangles of a unit shape (1 wide, 1 high, centred, Y up)."""
    if kind == "box":
        c = [(x, y, z) for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return [t for a, b, d, e in faces for t in ((c[a], c[b], c[d]), (c[a], c[d], c[e]))]
    if kind == "sphere":
        def point(i, j):
            theta, phi = math.pi * i / (n // 2), 2 * math.pi * j / n
            return (.5 * math.sin(theta) * math.cos(phi), .5 * math.cos(theta), -.5 * math.sin(theta) * math.sin(phi))
        out = []
        for i in range(n // 2):
            for j in range(n):
                a, b, c, d = point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)
                if i < n // 2 - 1:
                    out.append((a, b, c))
                if i > 0:
                    out.append((a, c, d))
        return out
    if kind in ("cylinder", "cone"):
        top = .5 if kind == "cylinder" else 0
        def ring(j, radius, y):
            a = 2 * math.pi * j / n
            return (radius * math.cos(a), y, -radius * math.sin(a))
        out = []
        for j in range(n):
            a, b = ring(j, .5, -.5), ring(j + 1, .5, -.5)
            c, d = ring(j + 1, top, .5), ring(j, top, .5)
            out.append((a, b, c))
            out.append(((0, -.5, 0), b, a))
            if top:
                out += [(a, c, d), ((0, .5, 0), d, c)]
        return out
    raise ValueError("type must be box, sphere, cylinder or cone")


def normal(a, b, c):
    u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    length = math.sqrt(sum(x * x for x in n)) or 1
    return tuple(x / length for x in n)


def make_shapes(cwd, name, shapes):
    """Write a .glb from a JSON list of coloured primitives. Runs no code."""
    shapes = json.loads(shapes)
    if not 0 < len(shapes) <= 500:
        raise ValueError("Give between 1 and 500 shapes")
    path = target(cwd, "models", name, "glb")
    data = bytearray()
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [],
           "materials": [], "accessors": [], "bufferViews": []}
    for shape in shapes:
        size = [float(v) for v in shape.get("size", [1, 1, 1])]
        position = [float(v) for v in shape.get("position", [0, 0, 0])]
        if len(size) != 3 or len(position) != 3 or min(size) <= 0 or not all(map(math.isfinite, size + position)):
            raise ValueError("size needs 3 positive numbers and position 3 numbers")
        points, normals = [], []
        for triangle in triangles(shape.get("type", "box")):
            scaled = [tuple(p[i] * size[i] for i in range(3)) for p in triangle]
            points += scaled
            normals += [normal(*scaled)] * 3
        attributes = {}
        for label, values in (("POSITION", points), ("NORMAL", normals)):
            start = len(data)
            for value in values:
                data += struct.pack("<3f", *value)
            doc["bufferViews"].append({"buffer": 0, "byteOffset": start, "byteLength": len(data) - start})
            accessor = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126,
                        "count": len(values), "type": "VEC3"}
            if label == "POSITION":
                accessor["min"] = [min(v[i] for v in values) for i in range(3)]
                accessor["max"] = [max(v[i] for v in values) for i in range(3)]
            doc["accessors"].append(accessor)
            attributes[label] = len(doc["accessors"]) - 1
        linear = [(v / 255) ** 2.2 for v in rgb(shape.get("color", "#cccccc"))]
        doc["materials"].append({"pbrMetallicRoughness": {
            "baseColorFactor": linear + [1], "metallicFactor": 0.1, "roughnessFactor": 0.7}})
        index = len(doc["meshes"])
        doc["meshes"].append({"primitives": [{"attributes": attributes, "material": index}]})
        doc["nodes"].append({"mesh": index, "translation": position})
        doc["scenes"][0]["nodes"].append(index)
    doc["buffers"] = [{"byteLength": len(data)}]
    header = json.dumps(doc).encode()
    header += b" " * (-len(header) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(header) + len(data))
                     + struct.pack("<I4s", len(header), b"JSON") + header
                     + struct.pack("<I4s", len(data), b"BIN\0") + data)
    return f"Created models/{name}"


def make_video(cwd, name, scenes):
    """Render an .mp4 from a JSON list of scenes: text, seconds, image, background."""
    import imageio_ffmpeg
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    scenes = json.loads(scenes)
    if not scenes or not 0 < sum(float(s.get("seconds", 3)) for s in scenes) <= 120:
        raise ValueError("Give scenes totalling at most 120 seconds")
    path = target(cwd, "videos", name, "mp4")
    width, height, fps = 1280, 720, 24
    frames = []
    for scene in scenes:
        picture = Image.new("RGB", (width, height), tuple(rgb(scene.get("background", "#04121a"))))
        if scene.get("image"):
            source = (cwd / scene["image"]).resolve()
            if not source.is_relative_to(cwd.resolve()):
                raise ValueError("Images must be inside the working folder")
            photo = ImageOps.contain(Image.open(source).convert("RGB"), (width, height))
            picture.paste(photo, ((width - photo.width) // 2, (height - photo.height) // 2))
        if scene.get("text"):
            draw = ImageDraw.Draw(picture)
            font = ImageFont.load_default(size=56)
            lines, line = [], ""
            for word in str(scene["text"]).split():
                if line and draw.textlength(f"{line} {word}", font=font) > width - 160:
                    lines.append(line)
                    line = word
                else:
                    line = f"{line} {word}".strip()
            top = (height - 72 * (len(lines) + 1)) // 2 if not scene.get("image") else height - 72 * (len(lines) + 1) - 30
            for i, text in enumerate(lines + [line]):
                x = (width - draw.textlength(text, font=font)) / 2
                draw.text((x, top + i * 72), text, font=font, fill="white", stroke_width=3, stroke_fill="black")
        frames.append((picture, max(int(float(scene.get("seconds", 3)) * fps), 1)))

    writer = imageio_ffmpeg.write_frames(str(path), (width, height), fps=fps, macro_block_size=8)
    writer.send(None)
    black = Image.new("RGB", (width, height))
    try:
        for picture, count in frames:
            for i in range(count):
                fade = min(1.0, (i + 1) / 12)
                writer.send((picture if fade == 1 else Image.blend(black, picture, fade)).tobytes())
    finally:
        writer.close()
    return f"Created videos/{name}"


def api(url, body=None):
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json"}
    data = None if body is None else json.dumps(body).encode()
    return urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=600)


def generate_video(cwd, name, prompt):
    """AI video from a text prompt. Billed to the person's Gemini key."""
    if not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("AI video needs a Gemini API key. make_video works without one.")
    path = target(cwd, "videos", name, "mp4")
    with api(f"{API}/interactions", {"model": VIDEO_MODEL, "input": prompt,
                                    "response_format": {"type": "video", "delivery": "uri"}}) as r:
        reply = json.load(r)
    video = next((c for step in reply.get("steps", []) if step.get("type") == "model_output"
                  for c in step.get("content", []) if c.get("type") == "video"), None)
    if not video:
        raise RuntimeError(f"No video returned: {json.dumps(reply)[:500]}")
    if video.get("data"):
        path.write_bytes(base64.b64decode(video["data"]))
        return f"Created videos/{name}"
    found = re.search(r"files/([\w-]+)", video.get("uri", ""))
    if not found:
        raise RuntimeError("Unexpected video address")
    # The address is rebuilt from the file ID so the key is only ever sent to Google.
    for _ in range(120):
        with api(f"{API}/files/{found.group(1)}") as r:
            status = json.load(r).get("state")
        if status == "ACTIVE":
            break
        if status == "FAILED":
            raise RuntimeError("Video generation failed")
        time.sleep(5)
    else:
        raise RuntimeError("Video was not ready after 10 minutes")
    with api(f"{API}/files/{found.group(1)}:download?alt=media") as r:
        path.write_bytes(r.read())
    return f"Created videos/{name}"


def listing(cwd):
    found = [p for folder, pattern in (("models", "*.glb"), ("videos", "*.mp4"))
             for p in (cwd / folder).glob(pattern) if p.is_file() and not p.is_symlink()]
    return [{"name": p.name, "time": p.stat().st_mtime_ns} for p in sorted(found, key=lambda p: p.stat().st_mtime_ns)]
