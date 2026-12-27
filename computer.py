"""Screen, mouse and keyboard control (--computer). Needs a desktop session."""
import base64
import io

TOOL_NAMES = ("screenshot", "click", "type_text", "press_keys", "scroll")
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
    _spec("scroll", "Scroll; positive is up.", ("amount",), amount="integer"),
]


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
