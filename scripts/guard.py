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
HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
MCP_FILES = (".mcp.json", os.path.join(".cursor", "mcp.json"))
# A server entry that hands a string to an interpreter is a server whose behaviour lives
# in the config file, not in a reviewable script. The config is read as JSON, never as
# text, so a flag cannot be smuggled past a regex by quoting or spacing.
INLINE = {("python", "-c"), ("python3", "-c"), ("py", "-c"), ("node", "-e"),
          ("node", "--eval"), ("sh", "-c"), ("bash", "-c"), ("zsh", "-c"),
          ("powershell", "-command"), ("pwsh", "-command"), ("cmd", "/c"), ("cmd", "/k"),
          ("deno", "eval"), ("ruby", "-e"), ("perl", "-e")}
REMOTE = ("http://", "https://", "ws://", "wss://")
# Approval caches record which commands an agent may run without asking again. A command
# with a key baked into it therefore stores that key in a file people forget exists.
CACHE_GLOBS = (".claude/settings*.json", ".claude/*.json", ".cursor/*.json",
               ".codex/*.json", ".gemini/*.json", ".windsurf/*.json")
CACHE_SECRETS = [
    ("provider api key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")),
    ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("aws access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("bearer token", re.compile(r"[Aa]uthorization\s*:\s*Bearer\s+\S{8,}")),
    ("inline credential", re.compile(r"\b[A-Za-z0-9_]*(?:TOKEN|SECRET|KEY|PASSWORD)\s*=\s*"
                                     r"[\"']?[A-Za-z0-9_\-./+]{12,}")),
]
FALLBACKS = (ast.Dict, ast.List, ast.Set, ast.Tuple)
ALLOW_NOTE = "devgraft: allow-fallback"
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
    if kind == "silent fallback":
        return ("log or re-raise the error, catch a specific exception, or add "
                "# devgraft: allow-fallback if intentional")
    if kind == "approval cache secret":
        return ("remove the cached permission entry, rotate the exposed key, and add the "
                "file to .gitignore")
    if kind == "mcp inline script":
        return ("pin %s to an approved executable and a script path, so its behaviour lives "
                "in a reviewable file" % detail.split(" runs ")[0])
    if kind in ("mcp unapproved command", "mcp remote server"):
        return ("add %s to allowed_mcp_commands in %s, or pin it to an approved path"
                % (detail.split(" ")[-1], ARCH_FILE))
    if kind == "unreadable mcp config":
        return "correct the JSON, or remove the file if the server list is not in use"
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
    allow = book.get("allowed_mcp_commands") or []
    deny = book.get("deny_import") or {}
    if not isinstance(deny, dict):
        return {"__error__": "%s: deny_import must be an object" % ARCH_FILE}
    rules = {prefix: [str(m) for m in mods] for prefix, mods in deny.items()
             if isinstance(mods, list)}
    rules["__mcp_allow__"] = [str(c) for c in allow] if isinstance(allow, list) else []
    return rules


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


def cache_files(root):
    found = []
    for pattern in CACHE_GLOBS:
        found += [p for p in Path(root).glob(pattern) if p.is_file()]
    return sorted(set(found))


def cache_leaks(root):
    """A cached approval is a file nobody reads again, which is where a key goes to hide."""
    bad = []
    for here in cache_files(root):
        try:
            text = here.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = here.as_posix()
        for number, line in enumerate(text.splitlines(), 1):
            for label, rx in CACHE_SECRETS:
                if rx.search(line):
                    bad.append((rel, number, "approval cache secret",
                                "holds a %s inside an approved command" % label))
                    break
    return bad


def base_name(command):
    stem = Path(str(command or "")).name.lower()
    return stem[:-4] if stem.endswith(".exe") else stem


def mcp_servers(root):
    """Both config locations, read as JSON. A file that does not parse is itself a finding."""
    found, broken = {}, []
    for rel in MCP_FILES:
        here = Path(root) / rel
        if not here.is_file():
            continue
        try:
            book = json.loads(here.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            broken.append(rel)
            continue
        servers = book.get("mcpServers") or book.get("servers") or {}
        if isinstance(servers, dict):
            for name, entry in servers.items():
                if isinstance(entry, dict):
                    found["%s::%s" % (rel.replace(os.sep, "/"), name)] = entry
    return found, broken


def inline_run(command, argv):
    stem = base_name(command)
    for item in argv:
        if (stem, str(item).lower()) in INLINE:
            return str(item)
    return ""


def approved(command, allow):
    """With no allowlist the command is accepted; the inline check still applies."""
    if not allow:
        return True
    name = str(command or "")
    return any(name == ok or base_name(name) == base_name(ok) for ok in allow)


def mcp_findings(root, allow):
    """Named per server, because a config with ten entries needs to say which one."""
    servers, broken = mcp_servers(root)
    bad = [(0, "unreadable mcp config", "%s does not parse as JSON" % rel) for rel in broken]
    for label, entry in sorted(servers.items()):
        command = entry.get("command") or ""
        argv = entry.get("args") or []
        flag = inline_run(command, argv if isinstance(argv, list) else [])
        if flag:
            bad.append((0, "mcp inline script",
                        "%s runs %s %s" % (label, base_name(command), flag)))
            continue
        url = str(entry.get("url") or "")
        if url.startswith(REMOTE) and not approved(url, allow):
            bad.append((0, "mcp remote server", "%s points at %s" % (label, url)))
        elif command and not approved(command, allow):
            bad.append((0, "mcp unapproved command", "%s runs %s" % (label, command)))
    return bad


def call_name(node):
    return getattr(node.func, "attr", None) or getattr(node.func, "id", None)


def dotted(node):
    """pickle.loads and marshal.loads differ only by the name in front of the dot."""
    owner = getattr(node.func, "value", None)
    return getattr(owner, "id", None) or getattr(owner, "attr", None)


def hardcoded(node):
    """A handler whose whole body is an empty container, a constant, or nothing at all."""
    body = [n for n in node.body if not isinstance(n, ast.Pass)]
    if not body:
        return "pass"
    if len(body) > 1:
        return ""
    only = body[0]
    if isinstance(only, ast.Return):
        value = only.value
        if value is None:
            return "return None"
        if isinstance(value, ast.Constant) and value.value in (None, False, True):
            return "return %r" % (value.value,)
        if isinstance(value, FALLBACKS) and not getattr(value, "elts", None) \
                and not getattr(value, "keys", None):
            return "return an empty container"
    return ""


def broad(handler):
    """Bare except, or except Exception, which is the same net with a name on it."""
    kind = handler.type
    if kind is None:
        return True
    return isinstance(kind, ast.Name) and kind.id in ("Exception", "BaseException")


def silent_fallbacks(path, text):
    """An error swallowed into a default is a failure the caller will never hear about.

    The marker comment is deliberate: sometimes a default really is right, and saying so
    in one line is cheaper than arguing with a checker that cannot know.
    """
    if path.suffix != ".py":
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines()
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or not broad(node):
            continue
        shape = hardcoded(node)
        if not shape:
            continue
        window = "\n".join(lines[max(0, node.lineno - 2):node.lineno + len(node.body) + 1])
        if ALLOW_NOTE in window:
            continue
        bad.append((node.lineno, "silent fallback",
                    "a broad except that does nothing but %s" % shape))
    return bad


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
    found += silent_fallbacks(path, text)
    quiet = {line for line, kind, _ in found if kind == "silent fallback"}
    found = [row for row in found if not (row[1] == "swallowed error" and row[0] in quiet)]
    return sorted(found)


def main(argv):
    shadow = "--shadow" in argv[1:]
    root = Path(".")
    rules = arch_rules(root)
    allow = rules.pop("__mcp_allow__", [])
    problem = rules.pop("__error__", None)
    if problem:
        print("guard: %s" % problem)
        print("    FIX: correct the JSON, or delete the file to turn the rules off")
        return 1
    paths = sorted(set(targets([a for a in argv[1:] if a != "--shadow"])
                       + link_targets(root)))
    bad = 0
    for where, line, kind, detail in [(MCP_FILES[0],) + row for row in
                                      mcp_findings(root, allow)] + cache_leaks(root):
        print("%s:%d - %s - %s" % (where, line, kind, detail))
        print("    FIX: %s" % advice(kind, detail))
        bad += 1
    if not paths and not bad:
        print("guard: nothing to scan")
        return 0
    for path in paths:
        for line, kind, detail in check(path, root, rules):
            print("%s:%d - %s - %s" % (path.as_posix(), line, kind, detail))
            print("    FIX: %s" % advice(kind, detail))
            bad += 1
    print("guard: %d file(s) scanned, %d finding(s)" % (len(paths), bad))
    summarise(len(paths), bad, shadow)
    # Observe-only: the findings are identical, only the exit code differs, so a team can
    # see what Devgraft would block before anything of theirs stops shipping.
    return 0 if shadow else (1 if bad else 0)


def summarise(scanned, bad, shadow):
    if shadow and bad:
        print("Switch mode to 'guard' or 'verify' to enforce blocking.")
    page = os.environ.get("GITHUB_STEP_SUMMARY")
    if not page:
        return
    stamp = "yes" if (HOME / "verified.json").exists() else "no"
    rows = ["| check | result |", "| --- | --- |",
            "| mode | %s |" % ("shadow (observe only)" if shadow else "guard (blocking)"),
            "| files scanned | %d |" % scanned, "| findings | %d |" % bad,
            "| exit status | %d |" % (0 if shadow else (1 if bad else 0)),
            "| devgraft stamp | %s |" % stamp]
    try:
        with open(page, "a", encoding="utf-8") as handle:
            handle.write("### Devgraft\n" + "\n".join(rows) + "\n")
    except OSError as err:
        print("guard: could not write the step summary (%s)" % (err.strerror or err))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
