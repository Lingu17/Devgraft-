#!/usr/bin/env python3
"""Embed the pillars and slash commands into worker/index.js so the edge never drifts.

Run after editing AGENTS.md or COMMANDS.md. CI runs it with --check and fails on drift.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "worker" / "index.js"
START = "// devgraft:rules start"
END = "// devgraft:rules end"
PILLAR = re.compile(r"^Pillar (\d+) \(([^)]+)\): (.+?)(?=\nPillar \d+ \(|\Z)", re.M | re.S)
COMMAND = re.compile(r"^## (/[a-z]+)\n\n(.+?)(?=\n## /|\Z)", re.M | re.S)
EXPECT = (38, 19)


def pillars():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    out = []
    for num, title, body in PILLAR.findall(text):
        out.append({"n": int(num), "title": title.strip(),
                    "body": " ".join(body.split())})
    return out


def commands():
    text = (ROOT / "COMMANDS.md").read_text(encoding="utf-8")
    out = []
    for name, body in COMMAND.findall(text):
        flat = " ".join(body.split())
        summary = flat.split(". ")[0].rstrip(".")
        out.append({"name": name, "summary": summary[:180], "body": flat})
    return out


def block():
    pil, cmd = pillars(), commands()
    if (len(pil), len(cmd)) != EXPECT:
        raise SystemExit("expected %d pillars and %d commands, parsed %d and %d"
                         % (EXPECT[0], EXPECT[1], len(pil), len(cmd)))
    lines = [START, "export const PILLARS = ["]
    lines += ["  %s," % json.dumps(p, ensure_ascii=False) for p in pil]
    lines += ["];", "export const COMMANDS = ["]
    lines += ["  %s," % json.dumps(c, ensure_ascii=False) for c in cmd]
    lines += ["];", END]
    return "\n".join(lines)


def render():
    text = TARGET.read_text(encoding="utf-8")
    head, _, rest = text.partition(START)
    _, _, tail = rest.partition(END)
    if not head or not tail:
        raise SystemExit("worker/index.js lost its rule markers")
    return head + block() + tail


def main(argv):
    body = render()
    if "--check" in argv:
        if TARGET.read_text(encoding="utf-8") == body:
            return 0
        print("worker/index.js is stale: run python3 scripts/sync_worker.py", file=sys.stderr)
        return 1
    with open(TARGET, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    print("embedded %d pillars and %d commands into %s"
          % (EXPECT[0], EXPECT[1], TARGET.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
