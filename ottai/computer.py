"""Screen, mouse and keyboard control (--computer). Needs a desktop session."""
import base64
import io
import subprocess
import sys

TOOL_NAMES = ("screenshot", "click", "type_text", "press_keys", "scroll", "point")
_scale = 1.0


def _spec(name, description, required=(), **props):
    return {"name": name, "description": description, "input_schema": {
        "type": "object", "required": list(required),
        "properties": {k: {"type": v} for k, v in props.items()}}}


TOOLS = [
    _spec("screenshot", "See the screen. Take one before and after acting."),
    _spec("click", "Click at screenshot coordinates. button is left or right.", ("x", "y"),
          x="integer", y="integer", button="string", double="boolean"),
    _spec("type_text", "Type ASCII text at the cursor.", ("text",), text="string"),
    _spec("press_keys", "Press a key or combination, such as enter or ctrl+s.", ("keys",), keys="string"),
    _spec("point", "Show the user where something is, without clicking.", ("x", "y", "label"),
          x="integer", y="integer", label="string"),
    _spec("scroll", "Scroll; positive is up.", ("amount",), amount="integer"),
]


# A small always-on-top marker that closes itself after a few seconds.
MARKER = """
import sys, tkinter as tk
x, y, label = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
root = tk.Tk(); root.overrideredirect(True); root.attributes("-topmost", True)
tk.Label(root, text="\\u25c9 " + label, bg="#04121a", fg="#38e8ff", font=("Arial", 14, "bold"), padx=8, pady=4).pack()
root.geometry(f"+{max(x - 10, 0)}+{max(y - 15, 0)}"); root.after(5000, root.destroy); root.mainloop()
"""


def gui():
    import pyautogui  # imported late: it fails without a display
    pyautogui.FAILSAFE = True  # moving the mouse to a corner aborts
    return pyautogui


def run(name, args):
    global _scale
    g = gui()
    if name == "screenshot":
        image = g.screenshot().convert("RGB")
        width, height = image.size
        if width > 1280:
            image = image.resize((1280, height * 1280 // width))
        _scale = g.size()[0] / image.size[0]
        data = io.BytesIO()
        image.save(data, "JPEG", quality=70)
        return [{"type": "text", "text": f"Screen {image.size[0]}x{image.size[1]}"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(data.getvalue()).decode()}}]
    if name == "click":
        g.click(int(args["x"] * _scale), int(args["y"] * _scale),
                button=args.get("button") or "left", clicks=2 if args.get("double") else 1)
    elif name == "type_text":
        if not args["text"].isascii():
            raise ValueError("Only ASCII text can be typed.")
        g.write(args["text"], interval=0.01)
    elif name == "press_keys":
        g.hotkey(*args["keys"].lower().split("+"))
    elif name == "point":
        where = [str(int(args["x"] * _scale)), str(int(args["y"] * _scale)), str(args["label"])[:80]]
        prefix = ["--marker"] if getattr(sys, "frozen", False) else ["-c", MARKER]  # packaged app
        subprocess.Popen([sys.executable, *prefix, *where])
    elif name == "scroll":
        g.scroll(args["amount"])
    return "Done."


def prune(messages):
    """Drop older screenshots so the conversation stays small."""
    for message in messages:
        if not isinstance(message["content"], list):
            continue
        for block in message["content"]:
            if block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                block["content"] = "[earlier screenshot removed]"
