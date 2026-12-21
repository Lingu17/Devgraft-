#!/usr/bin/env python3
"""Post-edit guard: secrets, swallowed errors, leftover stubs, AI tells, oversized functions."""
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

CODE = {".py", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".sh", ".ps1", ".c", ".cpp"}
SKIP = {".git", "node_modules", "dist", "build", ".next", "venv", "__pycache__"}
MAX_LINES = 40
OPENERS = {"urlopen"}
ARCH_FILE = ".devgraft-arch.json"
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


# One deterministic correction per finding. An agent reading a complaint with no remedy
# guesses, and a guessed remedy is how a secret becomes a slightly different secret.
FIXES = {
    "shell injection": "pass argv list with shell=False "
                       "(e.g., subprocess.run(shlex.split(cmd), shell=False))",
    "symlink escape": "keep symlinks inside repo_root or replace with a regular file",
    "unreadable link": "repair or remove the broken link",
    "hardcoded secret": "move it to an environment variable and read it with os.environ, "
                        "then rotate the exposed value",
    "leftover stub": "finish the work or delete the marker before committing",
    "swallowed error": "log it and re-raise, or handle the specific exception you expect",
    "banned AI word": "rewrite the sentence in plain words a reviewer would use",
    "outbound call with no timeout": "pass timeout=<seconds> so a hung peer cannot stall "
                                     "the caller forever",
    "unreadable": "check the path and its permissions, then re-run",
}


def advice(kind, detail):
    """Deterministic: the same finding always prints the same remedy."""
    if kind == "code from data":
        if detail.startswith(("eval", "exec")):
            return ("use ast.literal_eval() or an explicit dispatch dict instead of "
                    "dynamic execution")
        return "use json.loads() or a schema-validated format instead of pickle"
    if kind.startswith("function over"):
        return ("split %s so each part does one thing, keeping every function under %d lines"
                % (detail.split(" is ")[0], MAX_LINES))
    if kind == "forbidden import":
        return ("drop the import, or move the call behind a module this folder is allowed "
                "to use")
    return FIXES.get(kind, "correct the finding above before committing")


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


def arch_rules(root):
    """Absent file, absent feature: no parse, no walk, no cost when nobody opted in."""
    here = Path(root) / ARCH_FILE
    if not here.is_file():
        return {}
    try:
        book = json.loads(here.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"__error__": "%s does not parse as JSON" % ARCH_FILE}
    deny = book.get("deny_import") or {}
    if not isinstance(deny, dict):
        return {"__error__": "%s: deny_import must be an object" % ARCH_FILE}
    return {prefix: [str(m) for m in mods] for prefix, mods in deny.items()
            if isinstance(mods, list)}


def imported(tree):
    """Both import forms, with the line each one sits on."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(alias.name, node.lineno) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append((node.module, node.lineno))
    return out


def banned_here(rel, rules):
    """A rule names a folder prefix; a file under it inherits every module it forbids."""
    text = str(rel).replace("\\", "/")
    out = []
    for prefix, mods in rules.items():
        if prefix and text.startswith(prefix.replace("\\", "/")):
            out += [(m, prefix) for m in mods]
    return out


def arch_breaks(path, text, root, rules):
    """A dotted rule matches the module and anything under it, not a name that starts alike."""
    if path.suffix != ".py" or not rules:
        return []
    try:
        rel = path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return []
    forbidden = banned_here(rel, rules)
    if not forbidden:
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    bad = []
    for name, number in imported(tree):
        for mod, prefix in forbidden:
            if name == mod or name.startswith(mod + "."):
                bad.append((number, "forbidden import",
                            "%s may not import %s" % (prefix, name)))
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


def check(path, root=None, rules=None):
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
    found += arch_breaks(path, text, root or Path("."), rules or {})
    return sorted(found)


def main(argv):
    root = Path(".")
    rules = arch_rules(root)
    problem = rules.pop("__error__", None)
    if problem:
        print("guard: %s" % problem)
        print("    FIX: correct the JSON, or delete the file to turn the rules off")
        return 1
    paths = sorted(set(targets(argv[1:]) + link_targets(root)))
    if not paths:
        print("guard: nothing to scan")
        return 0
    bad = 0
    for path in paths:
        for line, kind, detail in check(path, root, rules):
            print("%s:%d - %s - %s" % (path.as_posix(), line, kind, detail))
            print("    FIX: %s" % advice(kind, detail))
            bad += 1
    print("guard: %d file(s) scanned, %d finding(s)" % (len(paths), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
