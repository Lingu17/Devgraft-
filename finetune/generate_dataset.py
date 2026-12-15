#!/usr/bin/env python3
"""Build a local SFT dataset from the devgraft rule set and benchmarks. Standard library only."""
import argparse, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYSTEM = "You are a senior engineer following the devgraft rule set."
PILLAR = re.compile(r"^Pillar (\d+) \(([^)]*)\): (.+)$", re.M)
FENCE = re.compile(r"```[a-z]*\n(.*?)```", re.S)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def pair(user, assistant):
    return {"messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": user},
                         {"role": "assistant", "content": assistant}]}


def from_pillars():
    out = []
    for num, title, body in PILLAR.findall(read("AGENTS.md")):
        out.append(pair("What does devgraft Pillar %s require?" % num,
                        "%s. %s" % (title, body.strip())))
        out.append(pair("Which devgraft pillar covers %s?" % title.lower(),
                        "Pillar %s. %s" % (num, body.strip())))
    return out


def from_commands():
    out = []
    text = read("COMMANDS.md")
    for block in text.split("\n## ")[1:]:
        head, _, body = block.partition("\n")
        name = head.strip()
        body = " ".join(body.split())
        if not name.startswith("/") or not body:
            continue
        out.append(pair("What does the devgraft %s command do?" % name, body))
    return out


def from_benchmarks():
    blocks = FENCE.findall(read("benchmarks/before_after.md"))
    out = []
    for i in range(0, len(blocks) - 1, 2):
        before, after = blocks[i].strip(), blocks[i + 1].strip()
        if not before or not after or before == after:
            continue
        out.append(pair("Rewrite this under the devgraft code diet and zero-AI-fingerprint "
                        "rules. Return only the rewritten version.\n\n" + before, after))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="generate a devgraft SFT dataset as JSONL")
    ap.add_argument("--out", default="devgraft_sft.jsonl")
    cfg = ap.parse_args(argv)
    rows = from_pillars() + from_commands() + from_benchmarks()
    with open(cfg.out, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=True) + "\n")
    print("wrote %d examples to %s" % (len(rows), cfg.out))
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
