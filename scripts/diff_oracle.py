#!/usr/bin/env python3
"""Signature diff oracle: pre-edit vs post-edit AST, blocked when callers are left behind."""
import ast, subprocess, sys
from pathlib import Path

SKIP = {".git", "node_modules", "dist", "build", ".next", "venv", "__pycache__"}
FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)


def git(args):
    out = subprocess.run(["git"] + args, capture_output=True, text=True)
    return out.returncode, out.stdout


def changed():
    code, text = git(["diff", "--name-only", "HEAD"])
    if code != 0:
        return None
    _, staged = git(["diff", "--cached", "--name-only"])
    names = set(text.split()) | set(staged.split())
    return sorted(n for n in names if n.endswith(".py") and Path(n).is_file())


def defs(tree):
    for node in tree.body:
        if isinstance(node, FUNC):
            yield node.name, node
        elif isinstance(node, ast.ClassDef):
            for sub in [s for s in node.body if isinstance(s, FUNC)]:
                yield "%s.%s" % (node.name, sub.name), sub


def exc_names(node):
    raised, caught = set(), set()
    for n in ast.walk(node):
        if isinstance(n, ast.Raise) and n.exc is not None:
            target = n.exc.func if isinstance(n.exc, ast.Call) else n.exc
            raised.add(getattr(target, "id", getattr(target, "attr", "error")))
        if isinstance(n, ast.ExceptHandler):
            for t in ast.walk(n.type) if n.type is not None else []:
                caught.add(getattr(t, "id", getattr(t, "attr", "")))
    return raised - caught


def sigs(src):
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    out = {}
    for name, node in defs(tree):
        a = node.args
        pos = [x.arg for x in list(a.posonlyargs) + list(a.args)]
        cut = len(pos) - len(a.defaults)
        out[name] = {"req": tuple(pos[:cut]), "opt": tuple(pos[cut:]),
                     "kw": tuple(sorted(x.arg for x in a.kwonlyargs)),
                     "star": (a.vararg is not None, a.kwarg is not None),
                     "raises": frozenset(exc_names(node))}
    return out


def faults(old, new):
    out = []
    for name, was in old.items():
        now = new.get(name)
        if now is None:
            if not name.split(".")[-1].startswith("_"):
                out.append((name, "removed from the module"))
            continue
        if was["req"] != now["req"]:
            out.append((name, "required args %s -> %s" % (list(was["req"]), list(now["req"]))))
        gone = [p for p in was["opt"] + was["kw"] if p not in now["opt"] + now["kw"]]
        if gone:
            out.append((name, "optional args dropped %s" % gone))
        if was["star"] != now["star"]:
            out.append((name, "star args %s -> %s" % (list(was["star"]), list(now["star"]))))
        fresh = sorted(now["raises"] - was["raises"])
        if fresh:
            out.append((name, "new unhandled error path %s" % fresh))
    return out


def callers(sym, skip):
    hits = []
    needle = sym.split(".")[-1]
    for path in Path(".").rglob("*.py"):
        parts = set(path.parts)
        if parts & SKIP or path.as_posix() in skip:
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if needle + "(" in line and "def " + needle not in line:
                hits.append("%s:%d" % (path.as_posix(), i))
    return hits[:5]


def inspect(rel, touched):
    code, old = git(["show", "HEAD:%s" % rel])
    if code != 0:
        return 0
    before, after = sigs(old), sigs(Path(rel).read_text(encoding="utf-8", errors="replace"))
    if before is None or after is None:
        print("[SKIP] %s does not parse" % rel)
        return 0
    bad = 0
    for name, why in faults(before, after):
        left = callers(name, touched)
        if not left:
            print("[SAFE] %s::%s %s, no caller outside this change" % (rel, name, why))
            continue
        print("[BREAK] %s::%s %s; callers: %s" % (rel, name, why, ", ".join(left)))
        print("    FIX: update %s to match the new signature or keep a "
              "backward-compatible default" % left[0])
        bad += 1
    return bad


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("-")]
    rels = args or changed()
    if rels is None:
        print("[SKIP] not a git repository, signature diff needs HEAD")
        return 0
    rels = [r for r in rels if r.endswith(".py")]
    if not rels:
        print("[OK] no python file changed, nothing to compare")
        return 0
    touched = set(rels)
    bad = sum(inspect(rel, touched) for rel in rels)
    print("[ORACLE] %d file(s) compared, %d breaking signature change(s)" % (len(rels), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
