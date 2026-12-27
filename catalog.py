"""Twenty remote MCP services that can be switched on with /mcp add <name>."""
import json
from pathlib import Path

import ottai_extras as extras

USER_FILE = Path.home() / ".ottai" / "mcp.json"

OPEN = {
    "deepwiki": "https://mcp.deepwiki.com/mcp",
    "cloudflare-docs": "https://docs.mcp.cloudflare.com/mcp",
    "exa": "https://mcp.exa.ai/mcp",
    "huggingface": "https://hf.co/mcp",
    "aws-knowledge": "https://knowledge-mcp.global.api.aws",
}
LOGIN = {
    "notion": "https://mcp.notion.com/mcp",
    "linear": "https://mcp.linear.app/mcp",
    "sentry": "https://mcp.sentry.dev/mcp",
    "atlassian": "https://mcp.atlassian.com/v1/mcp",
    "neon": "https://mcp.neon.tech/mcp",
    "supabase": "https://mcp.supabase.com/mcp",
    "netlify": "https://netlify-mcp.netlify.app/mcp",
    "intercom": "https://mcp.intercom.com/mcp",
    "webflow": "https://mcp.webflow.com/mcp",
    "canva": "https://mcp.canva.com/mcp",
    "stripe": "https://mcp.stripe.com/",
    "paypal": "https://mcp.paypal.com/mcp",
    "square": "https://mcp.squareup.com/mcp",
    "monday": "https://mcp.monday.com/mcp",
}
CATALOG = {
    **{name: {"url": url} for name, url in OPEN.items()},
    **{name: {"url": url, "oauth": True} for name, url in LOGIN.items()},
    "github": {"url": "https://api.githubcopilot.com/mcp",
               "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}"}},
}


def enabled():
    names = json.loads(USER_FILE.read_text()) if USER_FILE.exists() else []
    return [n for n in names if n in CATALOG]


def write(names):
    USER_FILE.parent.mkdir(parents=True, exist_ok=True)
    USER_FILE.write_text(json.dumps(sorted(set(names))))


def connect(state, names):
    """Connect catalog servers and add their tools. Returns the names that worked."""
    worked = []
    for name in names:
        tools, routes = extras.connect_mcp({"mcpServers": {name: CATALOG[name]}})
        if routes:
            state["mcp_tools"] = [t for t in state["mcp_tools"] if t["name"] not in routes] + tools
            state["mcp"].update(routes)
            worked.append(name)
    return worked


def command(state, text):
    """Handle /mcp, /mcp add <name> and /mcp remove <name>."""
    action, _, name = text.partition(" ")
    if action == "add" and name in CATALOG:
        if connect(state, [name]):
            write(enabled() + [name])
            print(f"Connected {name}")
    elif action == "remove" and name in enabled():
        write([n for n in enabled() if n != name])
        print(f"Removed {name}. Restart to drop its tools.")
    else:
        on = enabled()
        for item, spec in CATALOG.items():
            kind = "browser login" if spec.get("oauth") else "GITHUB_TOKEN" if "headers" in spec else "no login"
            print(f"{'*' if item in on else ' '} {item} ({kind})")
        print("/mcp add <name> or /mcp remove <name>")
