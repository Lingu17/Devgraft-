"""Point the agents you already use at Devgraft, without touching what you wrote.

Every editor keeps its instructions somewhere different, and most of them are files you
have already put your own notes in. This writes one pointer line per app, matched whole so
running it twice changes nothing, and never copies rule text into your repository.
"""
import argparse
import os
import sys
from pathlib import Path

MARK = "<!-- devgraft -->"
POINTER = ("%s Project rules: see AGENTS.md and COMMANDS.md in this repository. "
           "Load them before the first edit." % MARK)
APPS = {
    "claude": ("CLAUDE.md", POINTER),
    "cursor": (os.path.join(".cursor", "rules", "devgraft.mdc"),
               "---\ndescription: Project engineering rules\nalwaysApply: true\n---\n"
               + POINTER),
    "gemini": ("GEMINI.md", POINTER),
    "codex": ("AGENTS.md", POINTER),
    "copilot": (os.path.join(".github", "copilot-instructions.md"), POINTER),
    "windsurf": (os.path.join(".windsurf", "rules", "devgraft.md"), POINTER),
    "cline": (".clinerules", POINTER),
    "roo": (os.path.join(".roo", "rules", "devgraft.md"), POINTER),
    "aider": ("CONVENTIONS.md", POINTER),
}
WORKFLOW = os.path.join(".github", "workflows", "devgraft.yml")
WORKFLOW_BODY = """name: Devgraft
on: [push, pull_request]

jobs:
  devgraft:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Lingu17/Devgraft-@main
        with:
          mode: shadow
"""


def targets(which):
    names = sorted(APPS) + ["ci"] if which == "all" else [which]
    return [n for n in names if n == "ci" or n in APPS]


def present(root, name):
    path = WORKFLOW if name == "ci" else APPS[name][0]
    return (Path(root) / path).exists()


def plan(root, which):
    """One line per app so the checklist is readable before anything is written."""
    rows = []
    for name in targets(which):
        path = WORKFLOW if name == "ci" else APPS[name][0]
        here = Path(root) / path
        if not here.exists():
            rows.append((name, path, "create"))
        elif MARK in here.read_text(encoding="utf-8", errors="replace"):
            rows.append((name, path, "already wired"))
        else:
            rows.append((name, path, "append one line"))
    return rows


def write_pointer(root, name):
    """Append, never overwrite: these files are usually full of someone else's notes."""
    path = WORKFLOW if name == "ci" else APPS[name][0]
    here = Path(root) / path
    body = WORKFLOW_BODY if name == "ci" else APPS[name][1]
    try:
        here.parent.mkdir(parents=True, exist_ok=True)
        if not here.exists():
            here.write_text(body + "\n", encoding="utf-8")
            return "created"
        current = here.read_text(encoding="utf-8", errors="replace")
        if MARK in current or name == "ci":
            return "unchanged"
        gap = "" if current.endswith("\n") else "\n"
        with open(str(here), "a", encoding="utf-8") as handle:
            handle.write(gap + "\n" + POINTER + "\n")
        return "appended"
    except OSError as err:
        print("init: could not write %s (%s)" % (path, err.strerror or err), file=sys.stderr)
        return "failed"


def report(rows, dry):
    """Paths are shown with forward slashes so the checklist reads alike everywhere."""
    head = "would configure" if dry else "configuring"
    print("devgraft init: %s %d target(s)" % (head, len(rows)))
    for name, path, action in rows:
        print("  %-9s %-44s %s" % (name, str(path).replace("\\", "/"), action))


def finish(root):
    print("")
    print("Done. Verify it works:")
    print("  python3 scripts/guard.py --shadow      # reports findings, never blocks")
    print("  python3 scripts/guard.py               # same checks, blocks on findings")


def main(argv):
    ap = argparse.ArgumentParser(prog="devgraft init",
                                 description="point your agents at this repository")
    ap.add_argument("--app", default="all",
                    choices=["all", "ci"] + sorted(APPS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dest", default=".")
    ap.add_argument("--shadow", action="store_true", default=True)
    args = ap.parse_args(argv[1:])
    root = Path(args.dest).resolve()
    rows = plan(root, args.app)
    if not rows:
        print("init: nothing matches --app %s" % args.app, file=sys.stderr)
        return 1
    report(rows, args.dry_run)
    if args.dry_run:
        print("\nDry run: nothing was written.")
        return 0
    for name, _, _ in rows:
        write_pointer(root, name)
    finish(root)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
