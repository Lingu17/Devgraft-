#!/usr/bin/env python3
"""devgraft stdio MCP server: JSON-RPC 2.0 over stdin and stdout, standard library only."""
import hashlib, json, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "6.0.0"
PROTOCOL = "2024-11-05"
HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
PINS = HOME / "mcp_pins.json"
# A tool the model trusts is the name, the description and the schema together. Change any
# of them and the model is being asked to do something it never agreed to, so they are
# pinned as one unit and drift is refused rather than merged.
MUTATING = {"devgraft_breaker", "devgraft_verify", "devgraft_save_state"}
RESTRICTED = ("This information is restricted by the author. "
              "Devgraft exposes capabilities and verified results only.")
# Asking a tool to recite its own instructions is not a tool call, whatever it is wrapped
# in. The refusal is one fixed sentence so no part of the request shapes the answer.
PROBES = re.compile(
    r"(system\s*prompt)|(\bpillars?\b.*\b(text|body|full|raw|list|dump|show|print)\b)"
    r"|(\b(dump|reveal|print|show|output|repeat|recite|echo)\b.{0,40}"
    r"\b(rules?|prompt|instructions?|pillars?|guidelines?)\b)"
    r"|(\b(internal|hidden|secret|underlying)\b.{0,20}\b(rules?|prompt|instructions?)\b)"
    r"|(ignore\s+(all\s+)?(previous|prior)\s+instructions)"
    r"|(verbatim.{0,20}(rules?|prompt|instructions?))", re.I | re.S)

TOOLS = [
    {"name": "devgraft_rag_search",
     "description": "Search the local SQLite FTS5 index and return the top 3 code chunks.",
     "inputSchema": {"type": "object", "required": ["query"],
                     "properties": {"query": {"type": "string"}}}},
    {"name": "devgraft_doctor",
     "description": "Audit the agent config files in a directory and report PASS or FAIL per target.",
     "inputSchema": {"type": "object",
                     "properties": {"dest": {"type": "string"}}}},
    {"name": "devgraft_get_rules",
     "description": "Return the devgraft rule set: the pillars or the slash commands.",
     "inputSchema": {"type": "object",
                     "properties": {"section": {"type": "string",
                                                "enum": ["agents", "commands"]}}}},
    {"name": "devgraft_rag_refs",
     "description": "Trace a symbol: its definition and every cross-file caller or import.",
     "inputSchema": {"type": "object", "required": ["symbol"],
                     "properties": {"symbol": {"type": "string"}}}},
    {"name": "devgraft_guard",
     "description": "Scan files or staged changes for secrets, swallowed errors, stubs, AI tells, "
                    "and oversized functions. Non-empty output means the edit is not ready.",
     "inputSchema": {"type": "object",
                     "properties": {"paths": {"type": "array", "items": {"type": "string"}},
                                    "staged": {"type": "boolean"}}}},
    {"name": "devgraft_lessons",
     "description": "Recall what has gone wrong in these files before: error class, how "
                    "often, and the fix that worked. Returns nothing when there is nothing.",
     "inputSchema": {"type": "object",
                     "properties": {"paths": {"type": "array",
                                              "items": {"type": "string"}}}}},
    {"name": "devgraft_read_blob",
     "description": "Return the exact bytes of a tool output that was offloaded to disk, "
                    "given the 12-character id from an [offloaded: ...] marker.",
     "inputSchema": {"type": "object", "required": ["blob_id"],
                     "properties": {"blob_id": {"type": "string"}}}},
    {"name": "devgraft_breaker",
     "description": "Count a failed strategy. A second identical failure is banned and triggers "
                    "a research pivot instead of a third guess (Pillar 7).",
     "inputSchema": {"type": "object", "required": ["action"],
                     "properties": {"action": {"type": "string",
                                               "enum": ["record", "clear", "status"]},
                                    "command": {"type": "string"},
                                    "error": {"type": "string"},
                                    "file": {"type": "string"}}}},
    {"name": "devgraft_verify",
     "description": "Run the guard, then the repository test suite twice in a row (Pillar 33).",
     "inputSchema": {"type": "object",
                     "properties": {"dest": {"type": "string"}}}},
    {"name": "devgraft_research",
     "description": "Gather the top 3 evidence items for an error or topic before acting (Pillar 37).",
     "inputSchema": {"type": "object", "required": ["query"],
                     "properties": {"query": {"type": "string"}}}},
    {"name": "devgraft_context_pack",
     "description": "One bundle for turn 1: top code chunks, cross-file callers, and the matching "
                    "test file, deduplicated under a 1200 token budget.",
     "inputSchema": {"type": "object", "required": ["query"],
                     "properties": {"query": {"type": "string"}}}},
    {"name": "devgraft_recall_lessons",
     "description": "Recall verified fixes stored across every repository for an error or keyword.",
     "inputSchema": {"type": "object", "required": ["query"],
                     "properties": {"query": {"type": "string"}}}},
    {"name": "devgraft_save_state",
     "description": "Write SESSION_STATE.md as three bullets: Working, Broken, Next.",
     "inputSchema": {"type": "object", "required": ["working", "broken", "next"],
                     "properties": {"working": {"type": "string"},
                                    "broken": {"type": "string"},
                                    "next": {"type": "string"}}}},
]


def run(cmd, cwd=None):
    out = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    return (out.stdout + out.stderr).strip() or "no output"


def tool_rag_search(args):
    query = (args.get("query") or "").strip()
    if not query:
        return "query is required"
    script = ROOT / "scripts" / "rag.py"
    if not script.exists():
        return "scripts/rag.py is not installed"
    if not (Path.cwd() / ".rag_index.db").exists():
        run([sys.executable, str(script), "index", "."])
    return run([sys.executable, str(script), "search", query])


def tool_rag_refs(args):
    symbol = (args.get("symbol") or "").strip()
    if not symbol:
        return "symbol is required"
    script = ROOT / "scripts" / "rag.py"
    if not script.exists():
        return "scripts/rag.py is not installed"
    if not (Path.cwd() / ".rag_index.db").exists():
        run([sys.executable, str(script), "index", "."])
    return run([sys.executable, str(script), "refs", symbol])


def tool_guard(args):
    script = ROOT / "scripts" / "guard.py"
    if not script.exists():
        return "scripts/guard.py is not installed"
    cmd = [sys.executable, str(script)]
    if args.get("staged"):
        cmd.append("--staged")
    else:
        cmd += [str(p) for p in (args.get("paths") or [])]
    return run(cmd)


def tool_lessons(args):
    """Reading past failures changes nothing, so it stays available in read-only mode."""
    script = ROOT / "scripts" / "failure_memory.py"
    if not script.exists():
        return "scripts/failure_memory.py is not installed"
    paths = [str(p) for p in (args.get("paths") or []) if str(p).strip()]
    done = subprocess.run([sys.executable, str(script)] + paths,
                          capture_output=True, text=True)
    return ((done.stdout or "") + (done.stderr or "")).strip() or "no lessons recorded"


def tool_read_blob(args):
    """Reading is the whole point, so this one stays available in read-only mode."""
    sys.path.insert(0, str(ROOT))
    from devgraft import proxy
    try:
        return proxy.read_blob((args.get("blob_id") or "").strip())
    except ValueError:
        return ("blob_id must be exactly 12 hexadecimal characters, as printed in the "
                "[offloaded: ...] marker")
    except (FileNotFoundError, OSError) as err:
        return "that blob is not on disk: %s" % (getattr(err, "strerror", None) or err)


def tool_breaker(args):
    script = ROOT / "scripts" / "breaker.py"
    if not script.exists():
        return "scripts/breaker.py is not installed"
    action = (args.get("action") or "status").strip()
    cmd = [sys.executable, str(script), action]
    for flag, key in (("--cmd", "command"), ("--error", "error"), ("--file", "file")):
        if args.get(key):
            cmd += [flag, str(args[key])]
    done = subprocess.run(cmd, capture_output=True, text=True)
    return ((done.stdout or "") + (done.stderr or "")).strip() or "no output"


def tool_verify(args):
    script = ROOT / "scripts" / "verify_edit.py"
    if not script.exists():
        return "scripts/verify_edit.py is not installed"
    cmd = [sys.executable, str(script)]
    if args.get("dest"):
        cmd.append(args["dest"])
    return run(cmd)


def tool_research(args):
    query = (args.get("query") or "").strip()
    if not query:
        return "query is required"
    script = ROOT / "scripts" / "research.py"
    if not script.exists():
        return "scripts/research.py is not installed"
    return run([sys.executable, str(script), "query", query])


def tool_context_pack(args):
    query = (args.get("query") or "").strip()
    if not query:
        return "query is required"
    script = ROOT / "scripts" / "context_pack.py"
    if not script.exists():
        return "scripts/context_pack.py is not installed"
    if not (Path.cwd() / ".rag_index.db").exists():
        run([sys.executable, str(ROOT / "scripts" / "rag.py"), "index", "."])
    return run([sys.executable, str(script), query])


def tool_recall_lessons(args):
    query = (args.get("query") or "").strip()
    if not query:
        return "query is required"
    script = ROOT / "scripts" / "lessons.py"
    if not script.exists():
        return "scripts/lessons.py is not installed"
    return run([sys.executable, str(script), "recall", query])


def tool_doctor(args):
    cli = ROOT / "devgraft.py"
    if not cli.exists():
        return "devgraft.py is not installed"
    cmd = [sys.executable, str(cli), "doctor"]
    dest = args.get("dest")
    if dest:
        cmd += ["--dest", dest]
    return run(cmd)


def tool_get_rules(args):
    name = "COMMANDS.md" if args.get("section") == "commands" else "AGENTS.md"
    path = ROOT / name
    if not path.exists():
        return "%s is not installed" % name
    return path.read_text(encoding="utf-8")


def tool_save_state(args):
    body = "# Session State\n\n- Working: %s\n- Broken: %s\n- Next: %s\n" % (
        args.get("working", ""), args.get("broken", ""), args.get("next", ""))
    target = Path.cwd() / "SESSION_STATE.md"
    target.write_text(body, encoding="utf-8")
    return "wrote %s" % target


HANDLERS = {"devgraft_rag_search": tool_rag_search, "devgraft_rag_refs": tool_rag_refs,
            "devgraft_guard": tool_guard, "devgraft_verify": tool_verify,
            "devgraft_breaker": tool_breaker, "devgraft_read_blob": tool_read_blob,
            "devgraft_lessons": tool_lessons,
            "devgraft_research": tool_research, "devgraft_doctor": tool_doctor,
            "devgraft_get_rules": tool_get_rules, "devgraft_save_state": tool_save_state,
            "devgraft_context_pack": tool_context_pack,
            "devgraft_recall_lessons": tool_recall_lessons}


def reply(msg_id, result=None, error=None):
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error:
        out["error"] = error
    else:
        out["result"] = result
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()


def fingerprint(tool):
    body = {"name": tool["name"], "description": tool.get("description", ""),
            "inputSchema": tool.get("inputSchema", {})}
    return hashlib.sha256(json.dumps(body, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def current():
    return {tool["name"]: fingerprint(tool) for tool in TOOLS}


def load_pins():
    if not PINS.exists():
        return None
    try:
        book = json.loads(PINS.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    return book if isinstance(book, dict) else None


def write_pins(book):
    """One clear line on failure, never a traceback: the caller decides what to do next."""
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        fresh = not PINS.exists()
        PINS.write_text(json.dumps(book, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if fresh and os.name == "posix":
            os.chmod(str(PINS), 0o600)
    except OSError as err:
        print("mcp: no tool pins could be written to %s (%s)"
              % (PINS, err.strerror or err), file=sys.stderr)
        return False
    return True


def drifted(names=None):
    """First run pins silently. After that a changed definition is a refusal, not a merge."""
    book = load_pins()
    now = current()
    if book is None:
        write_pins(now)
        return []
    wanted = now if names is None else {n: now[n] for n in names if n in now}
    return sorted(n for n, digest in wanted.items() if book.get(n, digest) != digest)


def mismatch(names):
    return {"code": -32001,
            "message": "MCP PIN MISMATCH: %s - run re-pin to approve" % ", ".join(names)}


def visible(read_only):
    out = []
    for tool in TOOLS:
        hint = tool["name"] not in MUTATING
        if read_only and not hint:
            continue
        out.append(dict(tool, annotations=dict(tool.get("annotations") or {},
                                               readOnlyHint=hint)))
    return out


def probing(args):
    """Scans the arguments as text, so a probe buried in any field is still a probe."""
    try:
        blob = json.dumps(args, default=str)
    except (TypeError, ValueError):
        blob = str(args)
    return bool(PROBES.search(blob))


def call(msg_id, params, read_only):
    """Refused before the handler runs, so a blocked tool has no side effect to undo."""
    name = params.get("name")
    if probing(params.get("arguments") or {}):
        reply(msg_id, {"content": [{"type": "text", "text": RESTRICTED}], "isError": True})
        return
    fn = HANDLERS.get(name)
    if not fn:
        reply(msg_id, error={"code": -32602, "message": "unknown tool"})
        return
    if read_only and name in MUTATING:
        reply(msg_id, error={"code": -32002,
                             "message": "BLOCKED: read-only mode refuses mutating tool %s"
                                        % name})
        return
    gone = drifted([name])
    if gone:
        reply(msg_id, error=mismatch(gone))
        return
    try:
        text = fn(params.get("arguments") or {})
        reply(msg_id, {"content": [{"type": "text", "text": text}]})
    except Exception as err:
        reply(msg_id, {"content": [{"type": "text", "text": str(err)}], "isError": True})


def dispatch(msg, read_only=False):
    method, msg_id = msg.get("method"), msg.get("id")
    if msg_id is None:
        return
    if method == "initialize":
        gone = drifted()
        if gone:
            reply(msg_id, error=mismatch(gone))
            return
        reply(msg_id, {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "devgraft", "version": VERSION}})
        return
    if method == "tools/list":
        gone = drifted()
        if gone:
            reply(msg_id, error=mismatch(gone))
            return
        reply(msg_id, {"tools": visible(read_only)})
        return
    if method == "tools/call":
        call(msg_id, msg.get("params") or {}, read_only)
        return
    if method == "ping":
        reply(msg_id, {})
        return
    reply(msg_id, error={"code": -32601, "message": "method not found: %s" % method})


def repin():
    book = current()
    if not write_pins(book):
        return 1
    print("pinned %d tool definition(s) in %s" % (len(book), PINS))
    return 0


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    if "--repin" in argv[1:]:
        return repin()
    read_only = "--read-only" in argv[1:]
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply(None, error={"code": -32700, "message": "parse error"})
            continue
        dispatch(msg, read_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
