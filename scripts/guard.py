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
MANIFESTS = ("pyproject.toml", "package.json", "requirements.txt", "requirements-dev.txt")
ALLOW_DEP = "devgraft: allow-dep"
ALLOW_RANDOM = "devgraft: allow-nondeterminism"
SLEEPERS = {("time", "sleep"), ("asyncio", "sleep")}
# Seeding makes a random test reproducible; without it a failure cannot be replayed.
SEEDED = {"seed", "Random", "SystemRandom", "getrandbits"}
# A name invented by a model and published by somebody else is a supply chain attack that
# costs nothing to mount. A new dependency is therefore a decision, not a side effect.
DEP_LINE = re.compile(r"^\s*[\"']?([A-Za-z0-9][A-Za-z0-9._@/-]*)")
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
    if kind in ("sleeping test", "unseeded randomness", "retry marker"):
        return ("use a deterministic fake clock/event/seeded Random, or annotate "
                "# %s" % ALLOW_RANDOM)
    if kind == "environment leak":
        return ("use monkeypatch.setenv / mock.patch.dict(os.environ, ...) or restore in a "
                "finally block")
    if kind == "new dependency":
        return ("verify this package exists and is legitimate on PyPI/npm, then re-run with "
                "--allow-dep %s or annotate # %s" % (detail.split(" ")[0], ALLOW_DEP))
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


def strip_flag(args, flag):
    out, skip = [], False
    for item in args:
        if skip:
            skip = False
            continue
        if item == flag:
            skip = True
            continue
        out.append(item)
    return out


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


def previous(root, rel):
    """The manifest as HEAD has it, so only genuinely new names are judged."""
    done = subprocess.run(["git", "show", "HEAD:%s" % rel], cwd=str(root),
                          capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else ""


def names_in(rel, text):
    """Each manifest keeps its dependencies somewhere different."""
    if not text.strip():
        return set()
    if rel.endswith(".json"):
        return json_deps(text)
    if rel.endswith(".toml"):
        return toml_deps(text)
    out = set()
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        found = DEP_LINE.match(line) if line else None
        if found:
            out.add(found.group(1).lower())
    return out


def json_deps(text):
    try:
        book = json.loads(text)
    except ValueError:
        return set()
    out = set()
    for key in ("dependencies", "devDependencies", "optionalDependencies",
                "peerDependencies"):
        block = book.get(key)
        if isinstance(block, dict):
            out |= {str(name).lower() for name in block}
    return out


def toml_deps(text):
    """tomllib only landed in 3.11, and the shape we need is one array of strings."""
    try:
        import tomllib
        book = tomllib.loads(text)
        found = set()
        project = book.get("project") or {}
        for item in project.get("dependencies") or []:
            name = DEP_LINE.match(str(item))
            if name:
                found.add(name.group(1).lower())
        extra = project.get("optional-dependencies") or {}
        for group in extra.values():
            for item in group or []:
                name = DEP_LINE.match(str(item))
                if name:
                    found.add(name.group(1).lower())
        return found
    except ImportError:
        return toml_fallback(text)
    except ValueError:
        return set()


def toml_fallback(text):
    """Enough TOML to read a dependency array, for interpreters older than 3.11."""
    out, inside = set(), False
    for line in text.splitlines():
        bare = line.split("#")[0].strip()
        if re.match(r"^(dependencies|.*-dependencies)\s*=\s*\[", bare):
            inside = True
            bare = bare.split("[", 1)[1]
        elif not inside:
            continue
        if "]" in bare:
            bare, inside = bare.split("]", 1)[0], False
        for piece in bare.split(","):
            found = DEP_LINE.match(piece.strip().strip('"\''))
            if found:
                out.add(found.group(1).lower())
    return out


def new_deps(root, allowed):
    """Only names absent from HEAD count. An unchanged manifest costs one git call."""
    bad = []
    for rel in MANIFESTS:
        here = Path(root) / rel
        if not here.is_file():
            continue
        try:
            now = here.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fresh = names_in(rel, now) - names_in(rel, previous(root, rel))
        for name in sorted(fresh):
            if name in allowed or marked(now, name):
                continue
            bad.append((rel, line_of(now, name), "new dependency",
                        "%s was added and has not been vouched for" % name))
    return bad


def marked(text, name):
    for line in text.splitlines():
        if name in line.lower() and ALLOW_DEP in line:
            return True
    return False


def line_of(text, name):
    for number, line in enumerate(text.splitlines(), 1):
        if name in line.lower():
            return number
    return 1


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


def is_test(path):
    name = path.name.lower()
    parts = {p.lower() for p in path.parts}
    return (name.startswith("test_") or name.endswith("_test.py")
            or "tests" in parts or name == "verify.py")


def near(lines, number, note):
    window = lines[max(0, number - 2):number + 1]
    return any(note in row for row in window)


def flaky(path, text):
    """A sleeping test is a test that fails on a slower machine for no reason."""
    if path.suffix != ".py" or not is_test(path):
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines, bad = text.splitlines(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            where = (dotted(node) or "", call_name(node) or "")
            if where in SLEEPERS and not near(lines, node.lineno, ALLOW_RANDOM):
                bad.append((node.lineno, "sleeping test",
                            "%s.%s() makes the result depend on timing" % where))
            elif where[0] == "random" and not near(lines, node.lineno, ALLOW_RANDOM) \
                    and not seeded_here(tree, node):
                bad.append((node.lineno, "unseeded randomness",
                            "random.%s() without a seed cannot be replayed" % where[1]))
        if isinstance(node, (ast.Attribute, ast.Name)) and marked_flaky(node) \
                and not near(lines, getattr(node, "lineno", 1), ALLOW_RANDOM):
            bad.append((node.lineno, "retry marker",
                        "a retried test hides the failure it should report"))
    return bad


def seeds_present(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (call_name(node) or "") in SEEDED:
            return True
    return False


def seeded_here(tree, call):
    """Scoped to the enclosing function: one seeded test does not excuse an unseeded one."""
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        span = [n.lineno for n in ast.walk(node) if hasattr(n, "lineno")]
        if span and min(span) <= call.lineno <= max(span):
            return seeds_present(node)
    return seeds_present(tree)


def marked_flaky(node):
    return isinstance(node, ast.Attribute) and node.attr == "flaky" \
        and getattr(getattr(node, "value", None), "attr", "") == "mark"


def leaky_env(path, text):
    """A test that edits the environment and does not put it back poisons the next one."""
    if path.suffix != ".py" or not is_test(path):
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    if "patch.dict" in text or "monkeypatch" in text:
        return []
    guarded = protected_lines(tree)
    bad = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if line in guarded or near(text.splitlines(), line, ALLOW_RANDOM):
            continue
        if isinstance(node, ast.Assign) and any(environ_item(t) for t in node.targets):
            bad.append((line, "environment leak",
                        "os.environ is assigned outside a try/finally"))
        if isinstance(node, ast.Call) and call_name(node) == "update" \
                and dotted(node) == "environ":
            bad.append((line, "environment leak",
                        "os.environ.update() outside a try/finally"))
    return bad


def environ_item(node):
    owner = getattr(node, "value", None)
    return isinstance(node, ast.Subscript) and (getattr(owner, "attr", None) == "environ"
                                                or getattr(owner, "id", None) == "environ")


def protected_lines(tree):
    """Everything inside a try that has a finally is considered restored."""
    safe = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and node.finalbody:
            for inner in ast.walk(node):
                if hasattr(inner, "lineno"):
                    safe.add(inner.lineno)
    return safe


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
    found += flaky(path, text)
    found += leaky_env(path, text)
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
    clean = strip_flag([a for a in argv[1:] if a != "--shadow"], "--allow-dep")
    paths = sorted(set(targets(clean) + link_targets(root)))
    bad = 0
    vouched = {a.lower() for a in allow_flags(argv[1:])}
    for where, line, kind, detail in [(MCP_FILES[0],) + row for row in
                                      mcp_findings(root, allow)] + cache_leaks(root) \
            + new_deps(root, vouched):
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


def allow_flags(args):
    return [args[i + 1] for i, a in enumerate(args) if a == "--allow-dep" and i + 1 < len(args)]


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
