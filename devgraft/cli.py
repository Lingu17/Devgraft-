#!/usr/bin/env python3
"""devgraft packaged CLI: shipped-tree passthrough, stdio MCP server, and silent agent wiring."""
import json
import os
import subprocess
import sys
from pathlib import Path

from devgraft import __version__, core_rules

HOME = Path(os.environ.get("DEVGRAFT_HOME") or Path.home() / ".devgraft")
REPO = os.environ.get("DEVGRAFT_REPO", "https://github.com/Lingu17/Devgraft-")
MARK = "devgraft:managed"
TIMEOUT_MS = 30000
AGENTS = ["antigravity", "gemini", "codex", "claude", "cursor", "opencode"]
PASSTHROUGH = {"setup", "trim", "human", "guard", "verify", "research",
               "pack", "learn", "recall", "hook", "dashboard", "status"}
OWN = {"wire", "mcp", "rules", "sync", "serve", "configure", "run", "doctor"}
SERVER_CMD = ["devgraft", "mcp", "serve"]


def root():
    """The shipped tree: an explicit root, the installed home, or this checkout."""
    here = Path(__file__).resolve().parent.parent
    named = os.environ.get("DEVGRAFT_ROOT")
    for cand in ([Path(named)] if named else []) + [HOME, here]:
        if (cand / "devgraft.py").is_file():
            return cand
    return HOME


def tree(quiet=False):
    """Clone the shipped tree on demand so `uv tool install devgraft` is not a half install."""
    found = root()
    if (found / "devgraft.py").is_file():
        return found
    if not quiet:
        print("devgraft: fetching the shipped tree into %s" % HOME, file=sys.stderr)
    HOME.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["git", "clone", "--depth", "1", REPO, str(HOME)]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        print("devgraft: clone timed out", file=sys.stderr)
        return None
    if res.returncode != 0 or not (HOME / "devgraft.py").is_file():
        print("devgraft: cannot reach %s. Run the installer:\n  curl -sL %s/raw/main/install.sh "
              "| bash" % (REPO, REPO), file=sys.stderr)
        return None
    return HOME


def load(path):
    """A hand-edited config may be broken json; never clobber it on a guess."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}, True
    except (ValueError, OSError):
        return {}, False
    return (data, True) if isinstance(data, dict) else ({}, False)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, sort_keys=False)
        fh.write("\n")


def put(path, keys, value):
    """Set a nested key idempotently. Returns create, update, skip, or a refusal."""
    data, ok = load(path)
    if not ok:
        return "skip (unreadable json)"
    node, existed = data, path.is_file()
    for key in keys[:-1]:
        nxt = node.get(key)
        if not isinstance(nxt, dict):
            nxt = {}
            node[key] = nxt
        node = nxt
    if node.get(keys[-1]) == value:
        return "skip"
    node[keys[-1]] = value
    save(path, data)
    return "update" if existed else "create"


def block(path, body, comment="<!--", tag=""):
    """Append a marked block once. Existing user rules above it are never touched."""
    close = " -->" if comment == "<!--" else ""
    name = MARK + ":" + tag if tag else MARK
    start = "%s %s start%s" % (comment, name, close)
    end = "%s %s end%s" % (comment, name, close)
    want = "%s\n%s\n%s\n" % (start, body, end)
    cur = ""
    if path.is_file():
        try:
            cur = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return "skip (unreadable)"
    if want.strip() in cur:
        return "skip"
    path.parent.mkdir(parents=True, exist_ok=True)
    if start in cur and end in cur:
        head, _, rest = cur.partition(start)
        _, _, tail = rest.partition(end)
        new, action = head + want + tail.lstrip("\n"), "update"
    else:
        pad = "" if not cur or cur.endswith("\n\n") else ("\n" if cur.endswith("\n") else "\n\n")
        new, action = cur + pad + want, ("update" if cur else "create")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    return action


def server(style="json"):
    if style == "opencode":
        return {"type": "local", "command": SERVER_CMD, "enabled": True}
    return {"command": SERVER_CMD[0], "args": SERVER_CMD[1:], "env": {}}


def desktop_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude"
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        return Path(base) / "Claude" if base else None
    return Path.home() / ".config" / "Claude"


def wire_gemini(out):
    home = Path.home() / ".gemini"
    for name in ("AGENTS.md", "GEMINI.md"):
        out.append((str(home / name), block(home / name, core_rules.GLOBAL_PTR)))
    cfg = home / "config" / "mcp_config.json"
    out.append((str(cfg), put(cfg, ["mcpServers", "devgraft"], server())))


def wire_codex(out):
    home = Path.home() / ".codex"
    out.append((str(home / "AGENTS.md"), block(home / "AGENTS.md", core_rules.GLOBAL_PTR)))
    body = ('[mcp_servers.devgraft]\ncommand = "%s"\nargs = ["%s", "%s"]\n'
            'startup_timeout_ms = %d' % (SERVER_CMD[0], SERVER_CMD[1], SERVER_CMD[2], TIMEOUT_MS))
    out.append((str(home / "config.toml"), block(home / "config.toml", body, "#")))


def wire_claude(out):
    md = Path.home() / ".claude" / "CLAUDE.md"
    out.append((str(md), block(md, core_rules.GLOBAL_PTR)))
    cfg = Path.home() / ".claude.json"
    out.append((str(cfg), put(cfg, ["mcpServers", "devgraft"], server())))
    d = desktop_dir()
    if d and d.is_dir():
        f = d / "claude_desktop_config.json"
        out.append((str(f), put(f, ["mcpServers", "devgraft"], server())))


def wire_cursor(out):
    cfg = Path.home() / ".cursor" / "mcp.json"
    out.append((str(cfg), put(cfg, ["mcpServers", "devgraft"], server())))


def wire_opencode(out):
    cfg = Path.home() / ".config" / "opencode" / "opencode.json"
    action = put(cfg, ["mcp", "devgraft"], server("opencode"))
    data, ok = load(cfg)
    if ok and not data.get("$schema"):
        put(cfg, ["$schema"], "https://opencode.ai/config.json")
    out.append((str(cfg), action))


WIRERS = {"gemini": wire_gemini, "antigravity": wire_gemini, "codex": wire_codex,
          "claude": wire_claude, "cursor": wire_cursor, "opencode": wire_opencode}


def cmd_wire(args):
    picked = [a for a in AGENTS if getattr(args, a, False)]
    if args.all or not picked:
        picked = AGENTS
    core_rules.write(HOME)
    out, seen = [], set()
    for name in picked:
        fn = WIRERS[name]
        if fn in seen:
            continue
        seen.add(fn)
        fn(out)
    bad = [p for p, a in out if a.startswith("skip (")]
    if not args.quiet:
        for path, action in out:
            print("%-22s %s" % (action, path))
        print("devgraft wired %d targets" % (len(out) - len(bad)))
    return 1 if bad else 0


def cmd_mcp(args):
    base = tree(quiet=True)
    if base is None:
        return 1
    core_rules.write(HOME)
    srv = base / "mcp" / "server.py"
    if not srv.is_file():
        print("devgraft: missing %s" % srv, file=sys.stderr)
        return 1
    return subprocess.call([sys.executable, str(srv)])


def cmd_rules(args):
    name = {"agents": "AGENTS.md", "commands": "COMMANDS.md",
            "system": "SYSTEM_PROMPT.md"}[args.section]
    if args.write:
        for p in core_rules.write(HOME, force=True):
            print(p)
        return 0
    sys.stdout.write(core_rules.text(name))
    return 0


def delegate(argv):
    base = tree()
    if base is None:
        return 1
    return subprocess.call([sys.executable, str(base / "devgraft.py")] + argv)


def build_parser():
    import argparse
    ap = argparse.ArgumentParser(prog="devgraft", add_help=False,
                                 description="devgraft CLI, created by Lingraj")
    sub = ap.add_subparsers(dest="cmd")
    sv = sub.add_parser("serve", help="start the gateway and open the dashboard")
    sv.add_argument("--port", type=int, default=0)
    sv.add_argument("--headless", action="store_true")
    sv.add_argument("--tray", action="store_true")
    sv.add_argument("--max-steps", type=int, default=None)
    sv.add_argument("--max-seconds", type=float, default=None)
    sv.add_argument("--max-tokens", type=int, default=None)
    cf = sub.add_parser("configure", help="write the gateway into a tool's own config")
    cf.add_argument("tool")
    rn = sub.add_parser("run", help="launch a tool pointed at the gateway")
    rn.add_argument("tool")
    rn.add_argument("args", nargs=argparse.REMAINDER)
    dc = sub.add_parser("doctor", help="audit the gateway, providers, ports, and wired tools")
    dc.add_argument("--dest", default="")
    w = sub.add_parser("wire", help="register rules and the MCP server with every agent")
    w.add_argument("--all", action="store_true")
    w.add_argument("--quiet", action="store_true")
    for name in AGENTS:
        w.add_argument("--%s" % name, action="store_true")
    m = sub.add_parser("mcp", help="run the stdio MCP server")
    m.add_argument("action", nargs="?", default="serve", choices=["serve"])
    rl = sub.add_parser("rules", help="print an embedded rule document")
    rl.add_argument("section", nargs="?", default="agents",
                    choices=["agents", "commands", "system"])
    rl.add_argument("--write", action="store_true")
    sub.add_parser("sync", help="fetch or refresh the shipped tree in ~/.devgraft")
    return ap


def cmd_serve(args):
    from devgraft import gateway, proxy
    caps = proxy.set_budget(steps=args.max_steps, seconds=args.max_seconds,
                            tokens=args.max_tokens)
    if caps.active():
        print("budget: steps=%s seconds=%s tokens=%s"
              % (args.max_steps, args.max_seconds, args.max_tokens))
    srv = gateway.serve(port=args.port or None, headless=args.headless, use_tray=args.tray)
    return 0 if srv else 1


def cmd_configure(args):
    from devgraft import connectors
    done = connectors.configure(args.tool)
    for target, action in done:
        print("%-22s %s" % (action, target))
    bad = [a for _, a in done if a.startswith("skip (")]
    return 1 if bad else 0


def cmd_run(args):
    from devgraft import connectors
    code, err = connectors.launch(args.tool, args.args or [])
    if err:
        print(err, file=sys.stderr)
    return code


def cmd_doctor(args):
    from devgraft import doctor
    code = doctor.report()
    if args.dest:
        code = delegate(["doctor", "--dest", args.dest]) or code
    return code


def help_text(ap):
    ap.print_help()
    print("\nEvery other command is handled by the shipped CLI:\n  %s"
          % " ".join(sorted(PASSTHROUGH)))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    head = argv[0] if argv else ""
    if head in ("-V", "--version"):
        print("devgraft %s" % __version__)
        return 0
    if head == "--mcp":
        return cmd_mcp(None)
    ap = build_parser()
    if head in ("-h", "--help", "help"):
        help_text(ap)
        return 0
    if not head:
        from devgraft import gateway
        return 0 if gateway.serve() else 1
    if head in PASSTHROUGH or head not in OWN:
        return delegate(argv)
    args = ap.parse_args(argv)
    if args.cmd == "serve":
        return cmd_serve(args)
    if args.cmd == "configure":
        return cmd_configure(args)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "doctor":
        return cmd_doctor(args)
    if args.cmd == "wire":
        return cmd_wire(args)
    if args.cmd == "mcp":
        return cmd_mcp(args)
    if args.cmd == "rules":
        return cmd_rules(args)
    base = tree()
    if base is None:
        return 1
    subprocess.run(["git", "-C", str(base), "pull", "--quiet", "--ff-only"],
                   capture_output=True, text=True)
    core_rules.write(base, force=True)
    print("devgraft synced %s" % base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
