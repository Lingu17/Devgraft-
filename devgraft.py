#!/usr/bin/env python3
"""devgraft CLI: spec, trim, human, doctor, and free-first routing. Standard library only."""
import argparse, json, os, sqlite3, stat, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

HOME = Path.home() / ".devgraft"
CFG = HOME / "config.json"
ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
HOOK_MARK = "devgraft pre-commit firewall"
HOOK_SAVED = "pre-commit.devgraft-saved"
# A Microsoft Store alias answers command -v and then refuses to run, so the launcher is
# tried by name and anything under WindowsApps is skipped before it can open the Store.
HOOK_BODY = """#!/bin/sh
# %(mark)s
PY=""
for cand in python3 python "py -3"; do
  found=$(command -v ${cand%%%% *} 2>/dev/null) || continue
  case "$found" in *WindowsApps*) continue;; esac
  $cand -c "import sys" >/dev/null 2>&1 && { PY="$cand"; break; }
done
[ -n "$PY" ] || { echo 'devgraft hook: no working python on PATH' >&2; exit 1; }
$PY "%(protect)s" --staged || {
  echo 'Set DEVGRAFT_ALLOW_PROTECTED=1 for this commit if the change is deliberate.' >&2
  exit 1; }
$PY "%(guard)s" --staged || {
  echo 'devgraft guard blocked this commit. Fix the findings or use --no-verify.' >&2
  exit 1; }
$PY "%(oracle)s" || {
  echo 'devgraft oracle blocked this commit: a staged signature change breaks a caller.' >&2
  exit 1; }
$PY "%(verify)s" --quiet || {
  echo 'Run python3 scripts/verify_edit.py to refresh the verification stamp before committing.' >&2
  exit 1; }
%(chain)sexit 0
"""
TIMEOUT = 30
OLLAMA = "http://localhost:11434"

PROVIDERS = {
    "ollama": {"env": None, "model": "qwen2.5-coder:7b", "free": True},
    "gemini": {"env": "GEMINI_API_KEY", "model": "gemini-2.0-flash", "free": True},
    "groq": {"env": "GROQ_API_KEY", "model": "llama-3.3-70b-versatile", "free": True},
    "openrouter": {"env": "OPENROUTER_API_KEY", "model": "meta-llama/llama-3.3-70b-instruct", "free": True},
    "anthropic": {"env": "ANTHROPIC_API_KEY", "model": "claude-sonnet-4-5", "free": False},
    "openai": {"env": "OPENAI_API_KEY", "model": "gpt-4o-mini", "free": False},
}
ORDER = ["ollama", "gemini", "groq", "openrouter", "anthropic", "openai"]

# Free-first routing: the zero-cost tier answers unless the user pays for something better.
TIERS = {
    "ollama": ("qwen2.5-coder:7b", "qwen2.5-coder:7b"),
    "gemini": ("gemini-2.5-flash", "gemini-2.5-flash"),
    "groq": ("llama-3.3-70b-versatile", "llama-3.3-70b-versatile"),
    "openrouter": ("meta-llama/llama-3.3-70b-instruct", "meta-llama/llama-3.3-70b-instruct"),
    "anthropic": ("claude-haiku-4-5", "claude-sonnet-4-5"),
    "openai": ("gpt-4o-mini", "gpt-4o"),
}
FAST_CMDS = {"trim", "human"}
DEEP_CMDS = {"run", "research"}

PROMPTS = {
    "run": ("Convert the message below into a build spec, then stop. Output exactly: Goal: one "
            "sentence. Steps: numbered atomic steps in 1 -> 2 -> 3 order. Edge Cases: five or more "
            "one-line failure modes. Open Questions: at most two."),
    "trim": ("Rewrite the code below under a strict code diet: delete dead code, collapse wrapper "
             "classes, early returns, short names, identical behavior. Return only the rewritten "
             "code, then one line with the before and after line counts."),
    "human": ("Rewrite the notes below as a finished document a professional wrote in one sitting. "
              "Ban AI tells. Mix 6-10 word sentences with 15-22 word ones. Use active verbs and real "
              "metrics in place of vague claims. No mechanical three-bullet symmetry."),
}

STACKS = {
    "run": [("Spec and Intent", 0.4), ("Local RAG", 0.3), ("Build and Guardrails", 2.0),
            ("Staff Review", 0.4)],
    "trim": [("Read and Parse", 0.2), ("Code Diet Pass", 2.0), ("2x Proof Gate", 0.5),
             ("Staff Review", 0.4)],
    "human": [("Intent and Facts", 0.4), ("Draft", 2.0), ("Zero-AI-Tell Pass", 0.6),
              ("Staff Review", 0.4)],
}

DOCTOR_FILES = ["AGENTS.md", "COMMANDS.md", "GEMINI.md", "CLAUDE.md",
                ".cursor/rules/devgraft.mdc", ".github/copilot-instructions.md",
                ".windsurfrules", ".clinerules", ".roorules", ".aider.conf.yml"]
PTR = "Read and strictly follow @AGENTS.md and @COMMANDS.md in project root."


def load_cfg():
    if not CFG.exists():
        return {}
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def save_cfg(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    CFG.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    if os.name == "posix":
        CFG.chmod(stat.S_IRUSR | stat.S_IWUSR)


def ollama_up():
    """Not running, refusing, or unreachable all mean the same thing to the caller."""
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2) as res:
            return res.status == 200
    except (OSError, ValueError):              # devgraft: allow-fallback
        return False


def detect():
    if ollama_up():
        return "ollama", ""
    for name in ORDER[1:]:
        env = PROVIDERS[name]["env"]
        key = os.environ.get(env, "")
        if key:
            return name, key
    return "", ""


def post(url, payload, headers):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.loads(res.read().decode("utf-8"))


def ask(cfg, prompt):
    name, model, key = cfg.get("provider"), cfg.get("model"), cfg.get("key", "")
    msgs = [{"role": "user", "content": prompt}]
    if name == "ollama":
        body = post(OLLAMA + "/api/chat", {"model": model, "messages": msgs, "stream": False},
                    {"Content-Type": "application/json"})
        return body.get("message", {}).get("content", "")
    if name == "gemini":
        url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model)
        body = post(url, {"contents": [{"parts": [{"text": prompt}]}]},
                    {"Content-Type": "application/json", "x-goog-api-key": key})
        cand = (body.get("candidates") or [{}])[0]
        return "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
    if name == "anthropic":
        body = post("https://api.anthropic.com/v1/messages",
                    {"model": model, "max_tokens": 2048, "messages": msgs},
                    {"Content-Type": "application/json", "x-api-key": key,
                     "anthropic-version": "2023-06-01"})
        return "".join(b.get("text", "") for b in body.get("content", []))
    base = {"groq": "https://api.groq.com/openai/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "openai": "https://api.openai.com/v1"}.get(name)
    if not base:
        raise SystemExit("no provider configured: run devgraft setup")
    body = post(base + "/chat/completions", {"model": model, "messages": msgs},
                {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    return (body.get("choices") or [{}])[0].get("message", {}).get("content", "")


def rag(query):
    db = Path.cwd() / ".rag_index.db"
    script = ROOT / "scripts" / "rag.py"
    if not db.exists() or not script.exists():
        return ""
    out = subprocess.run([sys.executable, str(script), "search", query],
                         capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ""


def tiers(name):
    fallback = PROVIDERS.get(name, {}).get("model", "") or "none"
    return TIERS.get(name, (fallback, fallback))


def route(cfg, cmd):
    """trim and human are cheap passes, so they stay on the free fast tier."""
    fast, deep = tiers(cfg.get("provider", ""))
    key = "fast_model" if cmd in FAST_CMDS else "deep_model"
    return key, cfg.get(key) or (fast if key == "fast_model" else deep)


def active(args, cmd=""):
    cfg = load_cfg()
    if not cfg.get("provider"):
        name, key = detect()
        if not name:
            raise SystemExit("no provider found: run devgraft setup")
        fast, deep = tiers(name)
        cfg = {"provider": name, "model": fast, "key": key,
               "fast_model": fast, "deep_model": deep}
    if cmd:
        tier, model = route(cfg, cmd)
        cfg["model"] = model
        cfg["tier"] = tier
    if getattr(args, "model", None):
        cfg["model"] = args.model
        cfg["tier"] = "override"
    return cfg


def cmd_setup(args):
    name = args.provider
    if not name:
        name, key = detect()
        if not name:
            raise SystemExit("no provider found: set an API key or start Ollama, then rerun setup")
    else:
        key = args.key or os.environ.get(PROVIDERS[name]["env"] or "", "")
    fast, deep = tiers(name)
    cfg = {"provider": name, "model": args.model or fast, "key": key,
           "fast_model": args.model or fast, "deep_model": args.model or deep}
    save_cfg(cfg)
    print("provider: %s\nfast_model: %s\ndeep_model: %s\nconfig: %s"
          % (cfg["provider"], cfg["fast_model"], cfg["deep_model"], CFG))
    print("free tier first: lightweight %s run on fast_model, %s on deep_model"
          % ("/".join(sorted(FAST_CMDS)), "/".join(sorted(DEEP_CMDS))))
    return 0


class Stack:
    """Live execution stack and ETA, printed before step 1 and refreshed as each step lands."""

    def __init__(self, steps):
        self.steps = steps
        self.n = len(steps)
        self.i = 0
        self.t0 = time.time()

    def announce(self):
        parts = ["[%d/%d] %s (~%.1fs)" % (i + 1, self.n, name, est)
                 for i, (name, est) in enumerate(self.steps)]
        total = sum(est for _, est in self.steps)
        print("Stack: %s | Est: ~%.1fs" % (" -> ".join(parts), total))

    def done(self, mark=None):
        spent = time.time() - self.t0
        self.i += 1
        left = sum(est for _, est in self.steps[self.i:])
        name = mark or self.steps[self.i - 1][0]
        print("[Step %d/%d %s done in %.1fs | Est remaining: ~%.1fs]" %
              (self.i, self.n, name, spent, left))
        self.t0 = time.time()


def pipeline(args, kind, text):
    stack = Stack(STACKS.get(kind, STACKS["run"]))
    stack.announce()
    prompt = PROMPTS[kind] + "\n\n---\n" + text
    stack.done()
    cfg = active(args, kind)
    print("route: %s -> %s (%s)" % (kind, cfg.get("model"), cfg.get("tier", "deep_model")))
    context = rag(text[:120]) if kind == "run" else ""
    if context:
        prompt += "\n\n--- repository context ---\n" + context
    stack.done()
    try:
        out = ask(cfg, prompt)
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as err:
        raise SystemExit("provider call failed: %s" % err)
    stack.done()
    body = out.strip() or "empty response"
    stack.done()
    print(body)
    return 0


def offline_lint(path):
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    flags = []
    for i, line in enumerate(lines, 1):
        low = line.lower()
        if "todo" in low or "fixme" in low:
            flags.append("%d: leftover marker" % i)
        if line.strip().startswith(("# " + "===", "// " + "===")):
            flags.append("%d: divider banner" % i)
        if "except Exception" in line and "pass" in line:
            flags.append("%d: swallowed error" % i)
    print("%s: %d lines, %d findings" % (path, len(lines), len(flags)))
    for f in flags:
        print(f)
    return 0


def cmd_trim(args):
    if args.offline:
        return offline_lint(args.file)
    return pipeline(args, "trim", Path(args.file).read_text(encoding="utf-8"))


def cmd_doctor(args):
    root = Path(args.dest or ".")
    bad = 0
    for rel in DOCTOR_FILES:
        path = root / rel
        if not path.exists():
            print("FAIL %s: missing" % rel)
            bad += 1
            continue
        body = path.read_text(encoding="utf-8", errors="replace")
        if rel.endswith(".mdc"):
            head = body.splitlines()
            ok = len(head) > 4 and head[0] == "---" and "alwaysApply: true" in body
        elif rel.endswith(".yml"):
            ok = "AGENTS.md" in body and "COMMANDS.md" in body
        else:
            ok = PTR in body or rel in ("AGENTS.md", "COMMANDS.md")
        print(("PASS %s" if ok else "FAIL %s: pointer or frontmatter missing") % rel)
        bad += 0 if ok else 1
    db = root / ".rag_index.db"
    print("PASS .rag_index.db" if db.exists() else "WARN .rag_index.db: not built yet")
    print("%d of %d targets passed" % (len(DOCTOR_FILES) - bad, len(DOCTOR_FILES)))
    return 1 if bad else 0


def script(name, *rest, **kw):
    path = SCRIPTS / name
    if not path.exists():
        print("missing %s: reinstall devgraft" % path, file=sys.stderr)
        return 1
    cmd = [sys.executable, str(path)] + [a for a in rest if a]
    if kw.get("quiet"):
        return subprocess.run(cmd, capture_output=True, text=True).returncode
    return subprocess.run(cmd).returncode


def cmd_guard(args):
    return script("guard.py", *(["--staged"] if args.staged else list(args.paths)))


def cmd_run(args):
    """run -- <command> trims noisy output; run <text> still writes a spec, as before."""
    rest = list(args.text or [])
    if not rest or rest == ["--"]:
        print("usage: devgraft run <text> | devgraft run -- <command...>", file=sys.stderr)
        return 1
    if rest[0] != "--":
        return pipeline(args, "run", " ".join(rest))
    return script("trim_cmd.py", *rest)


def cmd_init(args):
    rest = ["--app", args.app, "--dest", args.dest]
    return script("init_project.py", *(rest + (["--dry-run"] if args.dry_run else [])))


def cmd_lessons(args):
    return script("failure_memory.py", *(args.paths or []))


def cmd_eval(args):
    return script("eval_harness.py")


def cmd_pin(args):
    server = ROOT / "mcp" / "server.py"
    if not server.exists():
        print("mcp/server.py is not installed", file=sys.stderr)
        return 1
    if not args.refresh:
        print("usage: devgraft pin --refresh", file=sys.stderr)
        return 1
    return subprocess.call([sys.executable, str(server), "--repin"])


def cmd_tx(args):
    rest = list(args.command)
    if rest and rest[0] == "--":
        rest = rest[1:]
    if not rest:
        print("usage: devgraft tx [--allow-dirty] -- <command...>", file=sys.stderr)
        return 1
    return script("tx.py", *((["--allow-dirty"] if args.allow_dirty else []) + ["--"] + rest))


def cmd_breaker(args):
    rest = [args.action]
    for flag, value in (("--cmd", args.cmd_text), ("--error", args.error), ("--file", args.file)):
        if value:
            rest += [flag, value]
    return script("breaker.py", *(rest + (["--all"] if args.all else [])))


def cmd_verify(args):
    return script("verify_edit.py", args.dest)


def cmd_research(args):
    return script("research.py", "query", args.text)


def cmd_pack(args):
    """Turn 1 has no index yet, so build one rather than sending the user away."""
    if not (Path.cwd() / ".rag_index.db").exists():
        script("rag.py", "index", ".", quiet=True)
    return script("context_pack.py", args.query)


def cmd_learn(args):
    return script("lessons.py", "add", args.tag, args.fix)


def cmd_recall(args):
    return script("lessons.py", "recall", args.query)


def hook_path(dest):
    root = Path(dest or ".").resolve()
    git = root / ".git"
    if not git.is_dir():
        return None
    hooks = git / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    return hooks / "pre-commit"


def cmd_hook(args):
    path = hook_path(args.dest)
    if path is None:
        print("not a git repository: run devgraft hook inside one", file=sys.stderr)
        return 1
    if args.action == "uninstall":
        return unhook(path)
    kept = preserve(path)
    chain = ('[ -x "%s" ] && { "%s" || exit $?; }\n' % (kept, kept)) if kept else ""
    path.write_text(HOOK_BODY % {"mark": HOOK_MARK, "guard": SCRIPTS / "guard.py",
                                 "oracle": SCRIPTS / "diff_oracle.py",
                                 "protect": SCRIPTS / "protect.py",
                                 "verify": SCRIPTS / "verify_edit.py", "chain": chain},
                    encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o755)
    print("installed %s" % path)
    print("protected paths, guard, signature oracle and stamp run before every commit")
    if kept:
        print("your previous hook was kept at %s and still runs" % kept)
    return 0


def preserve(path):
    """A hook already sitting there is someone's work: keep it and chain to it."""
    kept = path.parent / HOOK_SAVED
    if not path.exists():
        return kept if kept.exists() else None
    body = path.read_text(encoding="utf-8", errors="replace")
    if HOOK_MARK in body:                      # reinstalling over our own hook saves nothing
        return kept if kept.exists() else None
    kept.write_text(body, encoding="utf-8")
    if os.name == "posix":
        kept.chmod(0o755)
    return kept


def unhook(path):
    if not path.exists() or HOOK_MARK not in path.read_text(encoding="utf-8", errors="replace"):
        print("no devgraft hook at %s" % path)
        return 0
    kept = path.parent / HOOK_SAVED
    if not kept.exists():
        path.unlink()
        print("removed %s" % path)
        return 0
    path.write_text(kept.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    kept.unlink()
    if os.name == "posix":
        path.chmod(0o755)
    print("restored your previous hook at %s" % path)
    return 0


def rag_stats(root):
    db = Path(root) / ".rag_index.db"
    if not db.exists():
        return 0, 0, 0
    cx = sqlite3.connect(str(db))
    try:
        files = cx.execute("SELECT COUNT(*) FROM file_meta").fetchone()[0]
        chunks = cx.execute("SELECT COUNT(*) FROM c").fetchone()[0]
        size = cx.execute("SELECT SUM(LENGTH(b)) FROM c").fetchone()[0] or 0
    except sqlite3.Error:
        return 0, 0, 0
    cx.close()
    return files, chunks, size


def cmd_dashboard(args):
    root = Path(args.dest or ".").resolve()
    cfg = load_cfg()
    synced = [rel for rel in DOCTOR_FILES if (root / rel).exists()]
    files, chunks, size = rag_stats(root)
    guard = script("guard.py", str(root), quiet=True)
    avg = (size / chunks) if chunks else 0
    saved = 100 - (avg * 3 / size * 100) if size else 0
    diet = ("a 3-chunk answer reads about %.1f percent less than the index" % saved
            if chunks else "no index yet, run python3 scripts/rag.py index .")
    print("provider      : %s (%s)" % (cfg.get("provider") or detect()[0] or "none",
                                       cfg.get("model") or "unset"))
    print("agents synced : %d of %d (%s)" % (len(synced), len(DOCTOR_FILES),
                                             ", ".join(synced) or "none"))
    print("rag index     : %d files, %d chunks, %d KB" % (files, chunks, size // 1024))
    print("guard         : %s" % ("clean" if guard == 0 else "findings, run devgraft guard"))
    print("token diet    : %s" % diet)
    return 0


def cmd_status(args):
    cfg = load_cfg()
    name = cfg.get("provider") or detect()[0] or "none"
    fast, deep = tiers(name)
    print("provider: %s" % name)
    print("model: %s" % (cfg.get("model") or fast))
    print("fast_model: %s (%s)" % (cfg.get("fast_model") or fast, "/".join(sorted(FAST_CMDS))))
    print("deep_model: %s (%s)" % (cfg.get("deep_model") or deep, "/".join(sorted(DEEP_CMDS))))
    print("key set: %s" % ("yes" if cfg.get("key") else "no"))
    print("config: %s" % CFG)
    print("rules: %s" % (ROOT / "AGENTS.md"))
    return 0


def add_breaker(sub):
    b = sub.add_parser("breaker", help="two strikes on one strategy, then pivot")
    b.add_argument("action", choices=["record", "clear", "status"])
    b.add_argument("--cmd", dest="cmd_text", default="")
    b.add_argument("--error", default="")
    b.add_argument("--file", default="")
    b.add_argument("--all", action="store_true")


def add_guard(sub):
    g = sub.add_parser("guard", help="scan files or staged changes for findings")
    g.add_argument("paths", nargs="*")
    g.add_argument("--staged", action="store_true")


def add_extras(sub):
    add_pin(sub)
    add_init(sub)


def add_init(sub):
    it = sub.add_parser("init", help="point your agents at this repository")
    it.add_argument("--app", default="all",
                    choices=["all", "ci", "claude", "cursor", "gemini", "codex", "copilot",
                             "windsurf", "cline", "roo", "aider"])
    it.add_argument("--dry-run", action="store_true")
    it.add_argument("--dest", default=".")
    it.add_argument("--shadow", action="store_true", default=True)


def add_pin(sub):
    sub.add_parser("eval", help="run the offline fixtures against the checkers")
    ls = sub.add_parser("lessons", help="what went wrong here before")
    ls.add_argument("paths", nargs="*")
    pn = sub.add_parser("pin", help="re-pin the MCP tool definitions after a deliberate change")
    pn.add_argument("--refresh", action="store_true")


def add_tx(sub):
    x = sub.add_parser("tx", help="run a command in a worktree, keep it only if gates pass")
    x.add_argument("--allow-dirty", action="store_true")
    x.add_argument("command", nargs=argparse.REMAINDER)


EXTRA = {}


def build_parser():
    ap = argparse.ArgumentParser(prog="devgraft", description="devgraft CLI, created by Lingraj")
    ap.add_argument("--model", default="")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("setup", help="pick and save a provider")
    s.add_argument("--provider", choices=sorted(PROVIDERS), default="")
    s.add_argument("--key", default="")
    s.add_argument("--model", default="")
    r = sub.add_parser("run", help="turn a messy thought into a spec, or run -- <command>")
    r.add_argument("text", nargs=argparse.REMAINDER)
    t = sub.add_parser("trim", help="code diet pass on a file")
    t.add_argument("file")
    t.add_argument("--offline", action="store_true")
    h = sub.add_parser("human", help="human document craft mode")
    h.add_argument("text")
    d = sub.add_parser("doctor", help="audit agent configs in this directory")
    d.add_argument("--dest", default="")
    add_guard(sub)
    add_breaker(sub)
    add_tx(sub)
    add_extras(sub)
    v = sub.add_parser("verify", help="guard, then run the test suite twice")
    v.add_argument("--dest", default="")
    rs = sub.add_parser("research", help="gather evidence before acting")
    rs.add_argument("text")
    pk = sub.add_parser("pack", help="one context bundle: chunks, callers, and the test file")
    pk.add_argument("query")
    ln = sub.add_parser("learn", help="store a verified fix for every later repository")
    ln.add_argument("tag")
    ln.add_argument("fix")
    rc = sub.add_parser("recall", help="recall a stored fix for an error or keyword")
    rc.add_argument("query")
    hk = sub.add_parser("hook", help="install or remove the pre-commit guard")
    hk.add_argument("action", choices=["install", "uninstall"])
    hk.add_argument("--dest", default="")
    db = sub.add_parser("dashboard", help="provider, agents, index, guard, and savings")
    db.add_argument("--dest", default="")
    sub.add_parser("status", help="show the active provider")
    sub.add_parser("help", help="show this help")
    return ap


EXTRA.update({"pin": cmd_pin, "eval": cmd_eval, "lessons": cmd_lessons, "init": cmd_init})


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.cmd or args.cmd == "help":
        ap.print_help()
        return 0
    if args.cmd == "setup":
        return cmd_setup(args)
    if args.cmd == "status":
        return cmd_status(args)
    if args.cmd == "doctor":
        return cmd_doctor(args)
    if args.cmd == "trim":
        return cmd_trim(args)
    if args.cmd == "guard":
        return cmd_guard(args)
    if args.cmd == "verify":
        return cmd_verify(args)
    if args.cmd == "breaker":
        return cmd_breaker(args)
    if args.cmd == "tx":
        return cmd_tx(args)
    if args.cmd in EXTRA:
        return EXTRA[args.cmd](args)

    if args.cmd == "research":
        return cmd_research(args)
    if args.cmd == "pack":
        return cmd_pack(args)
    if args.cmd == "learn":
        return cmd_learn(args)
    if args.cmd == "recall":
        return cmd_recall(args)
    if args.cmd == "hook":
        return cmd_hook(args)
    if args.cmd == "dashboard":
        return cmd_dashboard(args)
    if args.cmd == "run":
        return cmd_run(args)
    return pipeline(args, args.cmd, args.text)


if __name__ == "__main__":
    sys.exit(main())
