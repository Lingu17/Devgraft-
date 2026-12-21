#!/usr/bin/env python3
"""Post-edit guard: secrets, swallowed errors, leftover stubs, AI tells, oversized functions."""
import ast, os, re, subprocess, sys
from pathlib import Path

CODE = {".py", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".sh", ".ps1", ".c", ".cpp"}
SKIP = {".git", "node_modules", "dist", ".next", "venv", "__pycache__"}
MAX_LINES = 40
OPENERS = {"urlopen"}
# Matched as calls through the AST, never as text, so a rule table or a test fixture that
# merely names one of these is not a finding. That is what keeps the rate at zero.
BUILTIN_EVAL = {"eval", "exec"}
UNPICKLE = {"loads", "load"}
UNSAFE_MODULES = {"pickle", "cPickle", "dill", "shelve"}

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


def link_targets(root):
    """Symlinks are checked whatever they point at, so extension filters cannot hide one."""
    out = []
    for base, dirs, names in os.walk(str(root)):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in dirs + names:
            here = Path(base) / name
            if here.is_symlink():
                out.append(here)
    return out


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


def call_name(node):
    return getattr(node.func, "attr", None) or getattr(node.func, "id", None)


def dotted(node):
    """pickle.loads and marshal.loads differ only by the name in front of the dot."""
    owner = getattr(node.func, "value", None)
    return getattr(owner, "id", None) or getattr(owner, "attr", None)


def dangerous(path, text):
    """Four calls that turn data into code or hand a string to a shell."""
    if path.suffix != ".py":
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node)
        if name in BUILTIN_EVAL and not getattr(node.func, "attr", None):
            bad.append((node.lineno, "code from data",
                        "%s() runs whatever it is given" % name))
        if name in UNPICKLE and dotted(node) in UNSAFE_MODULES:
            bad.append((node.lineno, "code from data",
                        "%s.%s() executes the payload it loads" % (dotted(node), name)))
        for key in node.keywords:
            if key.arg == "shell" and isinstance(key.value, ast.Constant) \
                    and key.value.value is True:
                bad.append((node.lineno, "shell injection",
                            "shell=True passes the string to a shell"))
    return bad


def escapes(path, root):
    """A symlink pointing out of the tree carries edits, or secrets, across the boundary."""
    try:
        if not path.is_symlink():
            return []
        here = path.resolve()
        base = root.resolve()
    except OSError as err:
        return [(0, "unreadable link", str(err))]
    try:
        here.relative_to(base)
    except ValueError:
        return [(0, "symlink escape", "resolves outside the repository to %s" % here)]
    return []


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


def check(path, root=None):
    links = escapes(path, root or Path("."))
    if links:
        return links
    if not path.is_file():                     # a link inside the tree, pointing at a directory
        return []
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
    found += dangerous(path, text)
    return sorted(found)


def main(argv):
    root = Path(".")
    paths = sorted(set(targets(argv[1:]) + link_targets(root)))
    if not paths:
        print("guard: nothing to scan")
        return 0
    bad = 0
    for path in paths:
        for line, kind, detail in check(path, root):
            print("%s:%d - %s - %s" % (path.as_posix(), line, kind, detail))
            bad += 1
    print("guard: %d file(s) scanned, %d finding(s)" % (len(paths), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
