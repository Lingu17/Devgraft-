#!/usr/bin/env python3
"""devgraft stdio MCP server: JSON-RPC 2.0 over stdin and stdout, standard library only."""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "6.0.0"
PROTOCOL = "2024-11-05"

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
            "devgraft_breaker": tool_breaker,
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


def dispatch(msg):
    method, msg_id = msg.get("method"), msg.get("id")
    if msg_id is None:
        return
    if method == "initialize":
        reply(msg_id, {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "devgraft", "version": VERSION}})
        return
    if method == "tools/list":
        reply(msg_id, {"tools": TOOLS})
        return
    if method == "tools/call":
        params = msg.get("params") or {}
        fn = HANDLERS.get(params.get("name"))
        if not fn:
            reply(msg_id, error={"code": -32602, "message": "unknown tool"})
            return
        try:
            text = fn(params.get("arguments") or {})
            reply(msg_id, {"content": [{"type": "text", "text": text}]})
        except Exception as err:
            reply(msg_id, {"content": [{"type": "text", "text": str(err)}], "isError": True})
        return
    if method == "ping":
        reply(msg_id, {})
        return
    reply(msg_id, error={"code": -32601, "message": "method not found: %s" % method})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply(None, error={"code": -32700, "message": "parse error"})
            continue
        dispatch(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
