"""Local AI gateway: dashboard, OpenAI and Anthropic proxy, and MCP over Streamable HTTP.

Binds to 127.0.0.1 only. The server can run shell-backed MCP tools, so it must never be
reachable off this machine; Host and Origin are checked to blunt DNS rebinding from a browser.
"""
import importlib.util
import json
import os
import threading
import time
import webbrowser
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from devgraft import __version__, budget, connectors, proxy, store

# Loopback by default: this server runs shell-backed MCP tools. A container has no other
# interface to reach, so DEVGRAFT_HOST exists for that case and is documented as deliberate.
HOST = os.environ.get("DEVGRAFT_HOST", "127.0.0.1")
LOCAL = {"localhost", "127.0.0.1", "[::1]", "::1"}
MAX_BODY = 8 << 20
STATIC = {"app.js": "text/javascript; charset=utf-8",
          "index.html": "text/html; charset=utf-8"}
PROTOCOL = "2024-11-05"
# An image or a package install can place the shipped tree anywhere; DEVGRAFT_ROOT names it.
ROOTS = [Path(p) for p in [os.environ.get("DEVGRAFT_ROOT")] if p]
ROOTS += [store.HOME, Path(__file__).resolve().parent.parent]
SINK = threading.local()
_MCP = None
_MCP_LOCK = threading.Lock()


def assets():
    for root in ROOTS:
        index = root / "dashboard" / "index.html"
        if index.is_file():
            return index.parent
    return ROOTS[-1] / "dashboard"


def mcp_module():
    """The stdio server already implements all ten tools; HTTP reuses its dispatch."""
    global _MCP
    with _MCP_LOCK:
        if _MCP is not None:
            return _MCP
        for root in ROOTS:
            path = root / "mcp" / "server.py"
            if not path.is_file():
                continue
            spec = importlib.util.spec_from_file_location("devgraft_mcp", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.reply = collect
            _MCP = mod
            return mod
    return None


def uptime():
    return int(time.time() - store.START)


def state():
    cfg = store.config()
    have = store.ready(cfg)
    return {
        "version": __version__, "port": store.PORT, "base": connectors.OPENAI_BASE,
        "mcp": connectors.MCP_URL, "uptime": uptime(), "local_key": store.local_key(),
        "guardrails": cfg["guardrails"], "telemetry": store.counters(),
        "prefix": proxy.prefix_stats(),
        "provider": cfg.get("provider") or (have[0] if have else ""),
        "providers": [{"name": n, "ready": n in have, "free": store.UPSTREAMS[n]["free"],
                       "model": store.model_for(n, cfg), "env": store.UPSTREAMS[n]["env"],
                       "keyed": bool(store.key_for(n, cfg))} for n in store.ORDER],
        "tools": [{"name": t, "auto": t in connectors.WIRERS,
                   "detail": connectors.DETAIL.get(t, ""),
                   "copy": connectors.COPY.get(t, "")} for t in connectors.TOOLS],
    }


def save_provider(body):
    cfg = store.config()
    name = body.get("name")
    if name not in store.UPSTREAMS:
        return {"ok": False, "error": "unknown provider"}
    entry = dict((cfg.get("providers") or {}).get(name) or {})
    if body.get("key"):
        entry["key"] = body["key"].strip()
    if body.get("model"):
        entry["model"] = body["model"].strip()
    if "enabled" in body:
        entry["enabled"] = bool(body["enabled"])
    cfg.setdefault("providers", {})[name] = entry
    if body.get("primary"):
        cfg["provider"] = name
        cfg["model"] = entry.get("model") or store.UPSTREAMS[name]["model"]
    store.save(cfg)
    return {"ok": True, "provider": name, "ready": name in store.ready()}


def test_provider(body):
    name = body.get("name")
    if name not in store.UPSTREAMS:
        return {"ok": False, "error": "unknown provider"}
    payload = {"model": store.model_for(name), "max_tokens": 16,
               "messages": [{"role": "user", "content": "reply with the word ready"}]}
    try:
        out, _ = proxy.send(name, payload, "openai")
    except Exception as err:
        return {"ok": False, "provider": name, "error": str(err)[:200]}
    return {"ok": True, "provider": name, "reply": json.dumps(out)[:200]}


def set_rails(body):
    cfg = store.config()
    rails = cfg["guardrails"]
    for key in store.GUARDRAILS:
        if key in body:
            rails[key] = bool(body[key])
    cfg["guardrails"] = rails
    store.save(cfg)
    return {"ok": True, "guardrails": rails}


def collect(msg_id, result=None, error=None):
    """The stdio server answers by writing to stdout; over HTTP we capture instead."""
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error:
        out["error"] = error
    else:
        out["result"] = result
    SINK.out = out


def mcp_call(body):
    """Returns the JSON-RPC reply, or None for a notification, which takes HTTP 202."""
    mod = mcp_module()
    if mod is None:
        return {"jsonrpc": "2.0", "id": body.get("id"),
                "error": {"code": -32603, "message": "mcp server missing: run devgraft sync"}}
    SINK.out = None
    mod.dispatch(body)
    out = getattr(SINK, "out", None)
    count_findings(body, out)
    return out


def count_findings(body, out):
    """guard and verify answer with one finding per line; an empty answer means clean."""
    if not out or (body.get("params") or {}).get("name") not in ("devgraft_guard",
                                                                 "devgraft_verify_edit"):
        return
    blocks = (out.get("result") or {}).get("content") or []
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    hits = [l for l in text.splitlines() if " - " in l]
    if hits:
        store.bump(findings=len(hits))


def rotate_key():
    cfg = store.config()
    cfg.pop("local_key", None)
    store.save(cfg)
    return {"ok": True, "local_key": store.local_key()}


class Handler(BaseHTTPRequestHandler):
    server_version = "devgraft/" + __version__
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        line = "%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args)
        try:
            with open(store.HOME / "gateway.log", "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            return

    def local_only(self):
        """A browser on this machine can reach a private port; a rebound DNS name must not."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        if host and host not in LOCAL and HOST == "127.0.0.1":
            self.send_json(403, {"error": "devgraft serves localhost only"})
            return False
        origin = self.headers.get("Origin")
        if origin:
            name = (urlparse(origin).hostname or "").strip("[]")
            if name not in LOCAL:
                self.send_json(403, {"error": "cross-origin request refused"})
                return False
        return True

    def body(self):
        self.body_read = True
        size = int(self.headers.get("Content-Length") or 0)
        if size <= 0 or size > MAX_BODY:
            return {}
        try:
            return json.loads(self.rfile.read(size).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def drain(self):
        """An unread body stays in the socket and corrupts the next keep-alive request."""
        if getattr(self, "body_read", False):
            return
        size = int(self.headers.get("Content-Length") or 0)
        while size > 0:
            chunk = self.rfile.read(min(size, 65536))
            if not chunk:
                break
            size -= len(chunk)

    def send_raw(self, code, data, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, code, obj):
        self.send_raw(code, json.dumps(obj).encode("utf-8"), "application/json")

    def send_file(self, rel, ctype):
        path = assets() / rel
        try:
            data = path.read_bytes()
        except OSError:
            self.send_json(404, {"error": "dashboard asset missing: %s" % rel})
            return
        self.send_raw(200, data, ctype)

    def do_GET(self):
        if not self.local_only():
            return
        route = urlparse(self.path).path.rstrip("/") or "/"
        if route in ("/", "/dashboard"):
            self.send_file("index.html", "text/html; charset=utf-8")
            return
        asset = route.lstrip("/")
        if asset in STATIC:
            self.send_file(asset, STATIC[asset])
            return
        if route == "/healthz":
            self.send_json(200, {"ok": True, "version": __version__, "uptime": uptime()})
            return
        if route == "/api/state":
            self.send_json(200, state())
            return
        if route == "/v1/models":
            self.send_json(200, proxy.models())
            return
        if route == "/mcp":
            self.send_json(405, {"error": "post json-rpc to /mcp", "protocol": PROTOCOL})
            return
        self.send_json(404, {"error": "no route for %s" % route})

    do_HEAD = do_GET

    def chat(self, inbound):
        payload = self.body()
        if not payload.get("messages"):
            self.send_json(400, {"error": {"message": "messages is required",
                                           "type": "invalid_request_error"}})
            return
        try:
            body, name, style = proxy.relay(payload, inbound)
        except budget.Exceeded as err:
            # 429: the request was refused for spending, not for anything about its content.
            self.send_json(429, {"error": {"message": str(err), "type": "budget_exceeded",
                                           "budget": {"kind": err.kind,
                                                      "observed": err.actual,
                                                      "limit": err.limit}}})
            return
        except LookupError as err:
            self.send_json(503, {"error": {"message": str(err), "type": "no_provider"}})
            return
        except ConnectionError as err:
            self.send_json(502, {"error": {"message": str(err), "type": "upstream_error"}})
            return
        model = payload.get("model") or store.model_for(name)
        out = (proxy.as_openai(body, style, model) if inbound == "openai"
               else proxy.as_anthropic(body, style, model))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Devgraft-Provider", name)
        data = json.dumps(out).encode("utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def api(self, route):
        if route == "/api/provider":
            self.send_json(200, save_provider(self.body()))
            return True
        if route == "/api/provider/test":
            self.send_json(200, test_provider(self.body()))
            return True
        if route == "/api/guardrails":
            self.send_json(200, set_rails(self.body()))
            return True
        if route == "/api/key/rotate":
            self.send_json(200, rotate_key())
            return True
        if route.startswith("/api/configure/"):
            tool = route.rsplit("/", 1)[-1]
            done = connectors.configure(tool)
            self.send_json(200, {"ok": not any(a.startswith("skip (") for _, a in done),
                                 "tool": tool,
                                 "targets": [{"target": t, "action": a} for t, a in done]})
            return True
        return False

    def do_POST(self):
        self.body_read = False
        if not self.local_only():
            return
        try:
            self.route_post()
        finally:
            self.drain()

    def route_post(self):
        route = urlparse(self.path).path.rstrip("/") or "/"
        if route == "/v1/chat/completions":
            self.chat("openai")
            return
        if route == "/v1/messages":
            self.chat("anthropic")
            return
        if route == "/mcp":
            out = mcp_call(self.body())
            if out is None:
                self.send_raw(202, b"", "application/json")
                return
            self.send_json(200, out)
            return
        if self.api(route):
            return
        self.send_json(404, {"error": "no route for %s" % route})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """HTTPServer resolves the host FQDN here, which stalls for tens of seconds on a
        machine with slow reverse DNS. A loopback server never uses the name."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[0], self.server_address[1]


def build(port):
    return Server((HOST, port), Handler)


def announce(port):
    """Write the bound port where a supervisor or a test can read it, with --port 0 in mind."""
    path = os.environ.get("DEVGRAFT_PORT_FILE")
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("%d\n" % port)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError as err:
        print("devgraft: cannot write %s (%s)" % (path, err))


def tray(url):
    """A real tray needs a GUI toolkit that is not in every Python build, so this degrades."""
    try:
        import tkinter as tk
    except ImportError:
        print("devgraft: no tkinter in this python, running headless on %s" % url)
        return
    win = tk.Tk()
    win.title("devgraft gateway")
    win.attributes("-topmost", True)
    tk.Label(win, text="devgraft is running", font=("TkDefaultFont", 12, "bold")).pack(padx=24,
                                                                                      pady=(18, 4))
    tk.Label(win, text=url).pack(padx=24)
    tk.Button(win, text="Open dashboard", command=lambda: webbrowser.open(url)).pack(pady=12)
    tk.Button(win, text="Quit", command=win.destroy).pack(pady=(0, 18))
    win.mainloop()


def serve(port=None, headless=False, use_tray=False, forever=True):
    port = int(store.PORT if port is None else port)
    try:
        srv = build(port)
    except OSError as err:
        print("devgraft: port %d is busy (%s). Pick another with --port." % (port, err))
        return None
    port = srv.server_address[1]
    url = "http://localhost:%d" % port
    announce(port)
    store.local_key()
    if not (assets() / "index.html").is_file() and not os.environ.get("DEVGRAFT_NO_SYNC"):
        from devgraft import cli
        cli.tree(quiet=True)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    print("devgraft gateway on %s" % url)
    print("  dashboard %s" % url)
    print("  openai    %s/v1" % url)
    print("  anthropic %s" % url)
    print("  mcp       %s/mcp" % url)
    if not headless and not use_tray and not os.environ.get("DEVGRAFT_NO_BROWSER"):
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    if not forever:
        return srv
    if use_tray:
        tray(url)
        srv.shutdown()
        return srv
    try:
        while thread.is_alive():
            thread.join(1)
    except KeyboardInterrupt:
        print("\ndevgraft gateway stopped")
        srv.shutdown()
    return srv
