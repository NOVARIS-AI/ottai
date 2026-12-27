"""The agent: model loop, tools, permissions and undo."""
import json
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import background, computer, extras, jarvis, media, permissions, providers, snapshots, three_d, ui

PROVIDER = os.getenv("OTTAI_PROVIDER", "anthropic")
MODEL = os.getenv("OTTAI_MODEL") or (
    providers.PROVIDERS[PROVIDER][2] if PROVIDER != "anthropic" else "claude-sonnet-5-6")
CWD = Path.cwd().resolve()
SKIP = {"node_modules", "venv", "__pycache__"}
def tool(name, description, *params):
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": {p: {"type": "string"} for p in params},
            "required": list(params),
        },
    }


READ_TOOLS = [
    {"name": "read_file", "description": "Read a text file, 2000 lines at a time.",
     "input_schema": {"type": "object", "required": ["path"], "properties": {
         "path": {"type": "string"}, "offset": {"type": "integer", "description": "First line, from 1."}}}},
    tool("list_files", "List files matching a glob such as **/*.py.", "pattern"),
    tool("search", "Regex search across files in the working directory.", "pattern"),
]
TOOLS = READ_TOOLS + [
    tool("todos", "Show your task list for multi-step work. One item per line, starting [ ] or [x].", "items"),
    tool("write_file", "Create or overwrite a file.", "path", "content"),
    tool("edit_file", "Replace one exact, unique snippet in a file.", "path", "old", "new"),
    tool("run_command", "Run a shell command.", "command"),
    tool("task", "Delegate research to a read-only subagent. Several calls in one reply run in parallel. "
                 "agent is a custom agent name, or empty.", "prompt", "agent"),
    tool("make_3d", "Create a 3D model with a Blender Python (bpy) script. The scene starts empty; "
                    "only build objects and materials, export is automatic. name ends in .glb or .stl.",
         "name", "script"),
    tool("make_shapes", "Build a simple 3D model, no Blender needed. shapes is a JSON list of "
                        '{"type": "box|sphere|cylinder|cone", "size": [x,y,z], "position": [x,y,z], "color": "#rrggbb"}. '
                        "Y is up. name ends in .glb.", "name", "shapes"),
    tool("make_video", "Make a slideshow or title video. scenes is a JSON list of "
                       '{"text": "...", "seconds": 3, "image": "optional/path.png", "background": "#rrggbb"}. '
                       "name ends in .mp4.", "name", "scenes"),
    tool("generate_video", "AI video from a description, using the user's paid Gemini key. name ends in .mp4.",
         "name", "prompt"),
    tool("remember", "Save a lasting fact about the user or their preferences.", "fact"),
    tool("remind", "Remind the user after some minutes.", "minutes", "message"),
    tool("system_status", "Time, CPU, memory, disk and battery of this computer."),
    tool("delegate", "Give a self-contained job to a subagent that can edit files and run commands. "
                     "agent is a custom agent name, or empty.", "prompt", "agent"),
    tool("web_fetch", "Fetch a web page as text.", "url"),
    tool("run_background", "Start a long-running shell command, such as a dev server.", "command"),
    tool("check_task", "Status and recent output of a background task.", "id"),
    tool("stop_task", "Stop a background task.", "id"),
    {"type": "web_search_20250305", "name": "web_search", "max_uses": 5}
    if PROVIDER == "anthropic" else tool("web_search", "Search the web.", "query"),
]

state = {"plan": False, "always": set(), "config": {}, "mcp": {}, "mcp_tools": [], "undo": [], "sandbox": False, "role": "", "yes": False, "in": 0, "out": 0, "cancel": False}
ask_lock = threading.Lock()


def system_prompt():
    text = f"You are Ottai, a coding agent working in {CWD}. Inspect code before changing it. Verify your changes. Be concise."
    notes = CWD / "OTTAI.md"
    if notes.exists():
        text += f"\n\nProject instructions:\n{notes.read_text()}"
    for skill in sorted(CWD.glob(".ottai/skills/*/SKILL.md")):
        body = skill.read_text(errors="ignore")
        found = re.search(r"^description:[ \t]*(?:[>|]-?\s*)?(.+)", body, re.M)
        about = (found.group(1) if found else body.strip().split("\n")[0])[:200]
        text += f"\nSkill at {skill.relative_to(CWD)}: {about} (read it when relevant)"
    if jarvis.recall():
        text += f"\nRemembered about the user:\n{jarvis.recall()}"
    agents = [a.stem for a in CWD.glob(".ottai/agents/*.md")]
    if agents:
        text += f"\nCustom subagents: {', '.join(agents)}"
    if state["plan"]:
        text += "\n\nPlan mode: do not change anything. Investigate and propose a plan."
    return text


def visible(path):
    parts = path.relative_to(CWD).parts
    return not any(p.startswith(".") or p in SKIP for p in parts) and path.resolve().is_relative_to(CWD)


def project_files(pattern="**/*"):
    return sorted(p for p in CWD.glob(pattern) if p.is_file() and visible(p))


def search(pattern):
    regex, hits = re.compile(pattern), []
    for path in project_files():
        try:
            lines = path.read_text().splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        hits += [f"{path.relative_to(CWD)}:{n}: {line[:200]}"
                 for n, line in enumerate(lines, 1) if regex.search(line)]
        if len(hits) >= 200:
            break
    return "\n".join(hits[:200]) or "No matches."


def allowed(name, detail):
    with ask_lock:
        return ask(name, detail)


def ask(name, detail):
    if name == "generate_video":  # costs money: ask every time, never unattended
        ui.show(name, detail)
        return not state["yes"] and ui.ask("Allow? [y]es / [N]o: ").strip().lower() in ("y", "a")
    if state["yes"]:  # unattended: approve actions, never sensitive reads
        ui.show(name, detail)
        return name != "read_sensitive"
    if name in state["always"]:
        ui.show(name, detail)
        return True
    ui.show(name, detail)
    answer = ui.ask("Allow? [y]es / [a]lways / [N]o: ").strip().lower()
    if answer == "a":
        state["always"].add(name)
    return answer in ("y", "a")


def checkpoint(path):
    state["undo"][-1]["files"].append((path, path.read_bytes() if path.exists() else None))


def undo():
    if not state["undo"]:
        return print("Nothing to undo.")
    record = state["undo"].pop()
    handled = set()
    if record["before"] and record["after"]:
        handled = snapshots.restore(record["before"], record["after"])
    for path, data in reversed(record["files"]):  # files git ignores
        if path in handled:
            continue
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(data)
        print(f"Restored {path}")


def args_in_order(name, args):
    second = {"make_shapes": "shapes", "make_video": "scenes", "generate_video": "prompt"}[name]
    return args["name"], args[second]


def use_tool(client, name, args):
    verdict = permissions.decide(state["config"].get("permissions", {}), name, args)
    if verdict == "deny":
        return "Blocked by a permission rule."
    error = extras.run_hooks(state["config"], "pre_tool", name, args)
    if error:
        raise RuntimeError(error)
    output = run_tool(client, name, args, verdict == "allow")
    error = extras.run_hooks(state["config"], "post_tool", name, args)
    if error and isinstance(output, list):
        return output + [{"type": "text", "text": error}]
    return f"{output}\n{error}" if error else output


def run_tool(client, name, args, preapproved=False):
    def approve(tool_name, detail):
        if preapproved and not (state["plan"] and tool_name != "web_fetch"):
            ui.show(tool_name, detail)
            return True
        return allowed(tool_name, detail)

    if name == "todos":
        ui.info(args["items"], style="yellow")
        return "Shown."
    if name == "read_file":
        path = Path(args["path"]).resolve()
        outside = not path.is_relative_to(CWD) or path.name.startswith(".env")
        if outside and not preapproved and not allowed("read_sensitive", str(path)):
            return "User denied this action."
        first = max(int(args.get("offset") or 1), 1)
        lines = path.read_text().splitlines(keepends=True)
        text = "".join(lines[first - 1:first + 1999])[:50_000]
        shown = first + len(text.splitlines()) - 1
        return text if shown >= len(lines) else f"{text}\n[{len(lines)} lines; continue at offset {shown + 1}]"
    if name == "list_files":
        return "\n".join(str(p.relative_to(CWD)) for p in project_files(args["pattern"])[:500]) or "No files."
    if name == "search":
        return search(args["pattern"])
    if name in ("task", "delegate"):
        sub = [{"role": "user", "content": args["prompt"]}]
        role = ""
        if args.get("agent"):
            role = (CWD / ".ottai" / "agents" / f'{Path(args["agent"]).name}.md').read_text()
        tools = READ_TOOLS
        if name == "delegate":  # everything except further delegation
            tools = [t for t in TOOLS + state["mcp_tools"] if t["name"] not in ("task", "delegate")]
        return agent(client, sub, tools, role, quiet=True) or "No answer."

    if name == "web_search":
        return client.search(MODEL, args["query"])
    if name == "check_task":
        return background.check(args["id"])
    if name == "stop_task":
        return background.stop(args["id"])
    if name == "remember":
        return jarvis.remember(args["fact"]) if approve(name, args["fact"]) else "User denied this action."
    if name == "remind":
        return jarvis.remind(args["minutes"], args["message"])
    if name == "system_status":
        return jarvis.status()
    if name == "screenshot":
        return computer.run(name, args) if approve(name, "Send a picture of the screen to the model") else "User denied this action."
    if name == "web_fetch":
        return extras.web_fetch(args["url"]) if approve(name, args["url"]) else "User denied this action."
    if state["plan"]:
        return "Blocked: plan mode is on."
    if name in state["mcp"]:
        server, remote = state["mcp"][name]
        if not approve(name, json.dumps(args)):
            return "User denied this action."
        return server.call(remote, args)
    if name in ("make_shapes", "make_video", "generate_video"):
        note = " (billed to your Gemini key)" if name == "generate_video" else ""
        if not approve(name, "\n".join(args.values()) + note):
            return "User denied this action."
        return getattr(media, name)(CWD, *args_in_order(name, args))
    if name == "make_3d":
        if not approve(name, f'{args["name"]}\n{args["script"]}'):
            return "User denied this action."
        return three_d.make(args["name"], args["script"], CWD, state["sandbox"])
    if name in computer.TOOL_NAMES:
        if not approve(name, json.dumps(args)):
            return "User denied this action."
        return computer.run(name, args)
    if name == "edit_file":
        path = Path(args["path"])
        text = path.read_text()
        count = text.count(args["old"])
        if count != 1:
            raise ValueError(f"old must match exactly once, matched {count}")
        detail = f'{path}\n--- old\n{args["old"]}\n+++ new\n{args["new"]}'
    else:
        detail = "\n".join(args.values())
    if not approve(name, detail):
        return "User denied this action."
    if name == "write_file":
        path = Path(args["path"]).resolve()
        checkpoint(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args["content"])
        return "Written."
    if name == "edit_file":
        checkpoint(path.resolve())
        path.write_text(text.replace(args["old"], args["new"]))
        return "Edited."
    if name == "run_background":
        command = extras.sandboxed(args["command"], CWD) if state["sandbox"] else args["command"]
        return background.start(command, shell=not state["sandbox"])
    if name == "run_command":
        command = args["command"]
        if state["sandbox"]:
            command = extras.sandboxed(command, CWD)
        r = subprocess.run(command, shell=not state["sandbox"], env=background.clean_env(), capture_output=True, text=True,
                           stdin=subprocess.DEVNULL,
                           errors="replace", timeout=120)
        return f"exit {r.returncode}\n{r.stdout}{r.stderr}"[-20_000:]
    raise ValueError(f"Unknown tool: {name}")


def to_dict(block):
    if block.type == "text":
        return {"type": "text", "text": block.text}
    if block.type == "tool_use":
        item = {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
        if getattr(block, "extra", None):
            item["extra"] = block.extra
        return item
    return block.model_dump(exclude_none=True)


def check_cancel():
    if state["cancel"]:
        raise KeyboardInterrupt


def call(client, block, cut_off):
    check_cancel()
    try:
        if cut_off:
            raise ValueError("Reply was cut off; use a smaller step.")
        output, failed = use_tool(client, block.name, block.input), False
    except Exception as e:
        output, failed = f"Error: {e}", True
    return {"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": failed}


def agent(client, messages, tools, role="", quiet=False):
    """Run until the model stops calling tools. Returns the final text."""
    while True:
        system = system_prompt() + (f"\n\n{role}" if role else "")
        spin = ui.spinner(quiet)
        try:
            with client.messages.stream(model=MODEL, max_tokens=16000, system=system,
                                        tools=tools, messages=messages) as stream:
                for chunk in stream.text_stream:
                    check_cancel()
                    spin.stop()
                    if not quiet:
                        print(chunk, end="", flush=True)
                reply = stream.get_final_message()
        finally:
            spin.stop()
        if not quiet:
            print()
        state["in"] += reply.usage.input_tokens
        state["out"] += getattr(reply.usage, "output_tokens", 0)
        if not reply.content:
            return ""
        messages.append({"role": "assistant", "content": [to_dict(b) for b in reply.content]})
        calls = [b for b in reply.content if b.type == "tool_use"]
        cut_off = reply.stop_reason == "max_tokens"
        if len(calls) > 1 and all(b.name == "task" for b in calls):
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda b: call(client, b, cut_off), calls))
        else:
            results = [call(client, b, cut_off) for b in calls]
        if results:
            if any(isinstance(r["content"], list) for r in results):
                computer.prune(messages)
            messages.append({"role": "user", "content": results})
        elif reply.stop_reason != "pause_turn":
            if not quiet:
                state["tokens"] = reply.usage.input_tokens
            return "".join(b.text for b in reply.content if b.type == "text")


def compact(client, messages):
    if not messages:
        return messages
    print("[compacting conversation]")
    ask = {"role": "user", "content": "Summarize this session: goal, decisions, files changed, what is left. Text only."}
    reply = client.messages.create(model=MODEL, max_tokens=4000, system=system_prompt(),
                                   tools=TOOLS + state["mcp_tools"], messages=messages + [ask])
    summary = "".join(b.text for b in reply.content if b.type == "text")
    if not summary:
        return messages
    state["tokens"] = 0
    return [{"role": "user", "content": f"Summary of the session so far:\n{summary}"},
            {"role": "assistant", "content": "Understood."}]


def turn(client, messages, prompt):
    start = len(messages)
    messages.append({"role": "user", "content": extras.with_images(prompt)})
    record = {"files": [], "before": None if state["yes"] else snapshots.take(), "after": None}
    state["undo"].append(record)
    state["cancel"] = False
    try:
        agent(client, messages, TOOLS + state["mcp_tools"], state["role"])
    except (KeyboardInterrupt, EOFError):
        del messages[start:]
        print("\n[stopped; file changes already made are kept]")
        return False
    except Exception as e:
        del messages[start:]
        print(f"\nError: {e}")
        return False
    finally:
        if record["before"]:
            record["after"] = snapshots.take()
    return True
