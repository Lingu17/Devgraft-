"""Health audit: is the gateway up, which providers can answer, which tools point here."""
import json
import socket
import urllib.error
import urllib.request
from pathlib import Path

from devgraft import connectors, store

TIMEOUT = 3
CHECKS = []
# urllib reads the system proxy on macOS, which sends even a loopback call through it.
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def line(ok, label, detail=""):
    CHECKS.append(ok)
    print("%-5s %-28s %s" % ("PASS" if ok else "FAIL", label, detail))
    return ok


def port_open(port):
    sock = socket.socket()
    sock.settimeout(TIMEOUT)
    try:
        sock.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def health(port):
    try:
        with DIRECT.open("http://127.0.0.1:%d/healthz" % port, timeout=TIMEOUT) as res:
            return json.loads(res.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return {}


def check_server(port):
    if not port_open(port):
        line(False, "gateway", "nothing listening on %d, start it with devgraft serve" % port)
        return False
    body = health(port)
    if not body.get("ok"):
        line(False, "gateway", "port %d is taken by something else" % port)
        return False
    line(True, "gateway", "up %ds on http://localhost:%d" % (body.get("uptime", 0), port))
    return True


def check_providers():
    cfg = store.config()
    have = store.ready(cfg)
    if not have:
        line(False, "providers", "none configured, add one in the dashboard")
        return
    line(True, "providers", "%s (primary: %s)" % (", ".join(have), cfg.get("provider") or have[0]))


def check_rules():
    missing = [n for n in ("AGENTS.md", "COMMANDS.md") if not (store.HOME / n).is_file()]
    line(not missing, "rules", "missing %s" % ", ".join(missing) if missing
         else "materialized in %s" % store.HOME)


def wired():
    """A tool counts as wired when its config names this gateway."""
    out = []
    for tool in connectors.TOOLS:
        paths = {
            "claude": Path.home() / ".claude" / "settings.json",
            "codex": Path.home() / ".codex" / "config.toml",
            "cursor": Path.home() / ".cursor" / "mcp.json",
            "opencode": Path.home() / ".config" / "opencode" / "opencode.json",
            "gemini": Path.home() / ".gemini" / "settings.json",
            "antigravity": Path.home() / ".gemini" / "settings.json",
            "aider": Path.home() / ".aider.conf.yml",
            "zed": Path.home() / ".config" / "zed" / "settings.json",
        }.get(tool)
        if not paths or not paths.is_file():
            continue
        try:
            if str(store.PORT) in paths.read_text(encoding="utf-8"):
                out.append(tool)
        except (OSError, UnicodeDecodeError):
            continue
    return out


def check_tools():
    names = wired()
    line(bool(names), "wired tools", ", ".join(names) if names
         else "none yet, run devgraft configure all")


def report(port=None):
    """Returns 0 when every check passed, 1 otherwise, so a script can gate on it."""
    del CHECKS[:]
    port = int(port or store.PORT)
    print("devgraft doctor")
    check_server(port)
    check_providers()
    check_rules()
    check_tools()
    counts = store.counters()
    line(True, "telemetry", "%d requests, %d tokens saved, %d secrets stopped"
         % (counts.get("requests", 0), counts.get("tokens_saved", 0),
            counts.get("blocked_secrets", 0)))
    return 0 if all(CHECKS) else 1
