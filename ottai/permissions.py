"""Allow and deny rules such as "run_command(git status*)" or "write_file(src/*)"."""
import fnmatch
import re

SHELL_CHARS = re.compile(r"[;&|<>`$\n\\(){}]")


def _matches(rule, name, subject):
    found = re.fullmatch(r"(\w+)(?:\((.*)\))?", rule, re.S)
    return bool(found) and found.group(1) == name and fnmatch.fnmatchcase(subject, found.group(2) or "*")


def decide(rules, name, args):
    """Returns "deny", "allow" or None (ask)."""
    subject = str(args.get("command") or args.get("path") or args.get("url") or "")
    if any(_matches(r, name, subject) for r in rules.get("deny", [])):
        return "deny"
    # A wildcard rule must not approve a chained or substituted shell command.
    if "command" in args and SHELL_CHARS.search(subject):
        return None
    if ".." in str(args.get("path", "")):
        return None
    if any(_matches(r, name, subject) for r in rules.get("allow", [])):
        return "allow"
