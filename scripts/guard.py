#!/usr/bin/env python3
"""Post-edit guard: secrets, swallowed errors, leftover stubs, AI tells, oversized functions."""
import ast, os, re, subprocess, sys
from pathlib import Path

CODE = {".py", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".sh", ".ps1", ".c", ".cpp"}
SKIP = {".git", "node_modules", "dist", ".next", "venv", "__pycache__"}
MAX_LINES = 40
OPENERS = {"urlopen"}

SECRETS = [
    ("aws access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("provider api key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("github token", re.compile(r"\bghp_[A-Za-z0-9]{30,}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
SWALLOW = [
    re.compile(r"except[^\n:]*:\s*(?:#[^\n]*)?\s*pass\b"),
    re.compile(r"catch\s*\([^)]*\)\s*\{\s*\}"),
    re.compile(r"catch\s*\{\s*\}"),
]
STUBS = ["TO" + "DO", "FIX" + "ME", "XX" + "X"]
TELLS = ["del" + "ve", "seam" + "less", "rob" + "ust", "lever" + "age", "tape" + "stry",
         "game-" + "changer", "piv" + "otal", "unle" + "ash"]
SPAN = re.compile(r"`[^`]*`|\"[^\"]*\"|'[^']*'")


def targets(args):
    if args and args[0] == "--staged":
        out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
                             capture_output=True, text=True)
        names = [n.strip() for n in out.stdout.splitlines() if n.strip()]
        return [Path(n) for n in names if Path(n).suffix in CODE and Path(n).is_file()]
    if args:
        out = []
        for a in args:
            p = Path(a)
            if p.is_dir():
                out += walk(p)
            elif p.is_file():
                out.append(p)
        return out
    return walk(Path("."))


def walk(root):
    out = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        out += [Path(base) / n for n in names if Path(n).suffix in CODE]
    return out


def long_funcs(path, text):
    if path.suffix != ".py":
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    bad = []
    for node in ast.walk(tree):
        # Pillar 35: an outbound call with no timeout is a production hang waiting to happen.
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if name in OPENERS and not any(k.arg == "timeout" for k in node.keywords):
                bad.append((node.lineno, "outbound call with no timeout",
                            "%s() needs timeout=" % name))
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        span = end - node.lineno + 1
        if span > MAX_LINES:
            bad.append((node.lineno, "function over %d lines" % MAX_LINES,
                        "%s is %d lines" % (node.name, span)))
    return bad


def swallowed(text):
    hits = []
    for rx in SWALLOW:
        for m in rx.finditer(text):
            hits.append((text[:m.start()].count("\n") + 1, "swallowed error",
                         "handle it or re-raise"))
    return hits


def scan_line(i, line, bare):
    hits = []
    for kind, rx in SECRETS:
        if rx.search(line):
            hits.append((i, "hardcoded secret", kind))
    for stub in STUBS:
        if stub in line:
            hits.append((i, "leftover stub", stub))
    low = bare.lower()
    for tell in TELLS:
        if tell in low:
            hits.append((i, "banned AI word", tell))
    return hits


def check(path):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        return [(0, "unreadable", str(err))]
    found = []
    generated = False
    for i, line in enumerate(text.splitlines(), 1):
        if "devgraft:rules start" in line:
            generated = True
        elif "devgraft:rules end" in line:
            generated = False
        elif not generated:
            found += scan_line(i, line, SPAN.sub("", line))
    found += swallowed(text)
    found += long_funcs(path, text)
    return sorted(found)


def main(argv):
    paths = targets(argv[1:])
    if not paths:
        print("guard: nothing to scan")
        return 0
    bad = 0
    for path in sorted(paths):
        for line, kind, detail in check(path):
            print("%s:%d - %s - %s" % (path.as_posix(), line, kind, detail))
            bad += 1
    print("guard: %d file(s) scanned, %d finding(s)" % (len(paths), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
