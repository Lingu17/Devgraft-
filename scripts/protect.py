"""Files an agent must not quietly rewrite to make its own work pass.

Every one of these either decides whether a change is accepted or proves that it was
checked. An edit that widens a test, relaxes the guard, or rewrites the workflow can turn
a red run green without fixing anything, so changing them is a deliberate act with a flag
on it rather than a side effect of ordinary work.
"""
import os
import subprocess
import sys
from pathlib import Path

PROTECTED = ("tests/", "scripts/guard.py", "scripts/verify_edit.py", "scripts/protect.py",
             ".github/workflows/", ".cursor/mcp.json", ".vscode/tasks.json", ".claude/")


def allowed():
    """Opt-in only. An unset or empty variable is never a yes."""
    return os.environ.get("DEVGRAFT_ALLOW_PROTECTED", "").strip() not in ("", "0", "false")


def normal(rel):
    """lstrip("./") would eat the leading dot of .github and .claude, so strip the prefix."""
    text = str(rel).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lstrip("/")


def offenders(paths):
    """A directory pattern matches anything beneath it; a file pattern matches exactly."""
    hits = []
    for rel in paths:
        text = normal(rel)
        if not text:
            continue
        for pattern in PROTECTED:
            if text == pattern or (pattern.endswith("/") and text.startswith(pattern)):
                hits.append(text)
                break
    return sorted(set(hits))


def staged(root):
    done = subprocess.run(["git", "diff", "--cached", "--name-only", "-z"], cwd=str(root),
                          capture_output=True, text=True)
    if done.returncode != 0:
        return []
    return [rel for rel in done.stdout.split("\0") if rel]


def report(hits):
    print("BLOCKED (protected path): %s" % ", ".join(hits))
    print("These files decide whether a change passes, so changing them is deliberate.")
    print("Pass --allow-protected, or set DEVGRAFT_ALLOW_PROTECTED=1, if you mean it.")


def main(argv):
    args = argv[1:]
    root = Path.cwd().resolve()
    hits = offenders(staged(root) if "--staged" in args else
                     [a for a in args if not a.startswith("-")])
    if not hits:
        return 0
    if "--allow-protected" in args or allowed():
        print("protected paths changed with permission: %s" % ", ".join(hits))
        return 0
    report(hits)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
