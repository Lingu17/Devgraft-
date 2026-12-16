"""Per-tool wiring: write the gateway base URL into each tool's own config, or hand back one line.

A tool is only written to when its config path and key names are known and stable. Everything
else gets a copy line, because guessing a key name silently breaks a working editor.
"""
import json
import os
import sys
from pathlib import Path

from devgraft import store
from devgraft.cli import block, put

HOST = "127.0.0.1"
BASE = "http://localhost:%d" % store.PORT
OPENAI_BASE = BASE + "/v1"
MCP_URL = BASE + "/mcp"
TOOLS = ["claude", "codex", "cursor", "cline", "copilot", "opencode", "gemini", "antigravity",
         "aider", "zed", "windsurf"]
DETAIL = {
    "claude": "Writes the base URL and auth token into ~/.claude/settings.json, and the MCP "
              "endpoint into ~/.claude.json.",
    "codex": "Adds a devgraft model provider to ~/.codex/config.toml and makes it the default.",
    "cursor": "Registers the MCP endpoint in ~/.cursor/mcp.json. The base URL is a settings "
              "field Cursor does not read from a file.",
    "opencode": "Adds the provider and the MCP endpoint to ~/.config/opencode/opencode.json.",
    "gemini": "Registers the MCP endpoint in ~/.gemini/settings.json.",
    "antigravity": "Registers the MCP endpoint in the Gemini settings Antigravity shares.",
    "aider": "Writes openai-api-base into ~/.aider.conf.yml.",
    "zed": "Sets the OpenAI api_url in ~/.config/zed/settings.json.",
}
LAUNCH = {
    "claude": ["claude"],
    "codex": ["codex"],
    "opencode": ["opencode"],
    "aider": ["aider"],
    "gemini": ["gemini"],
}
COPY = {
    "antigravity": "In Antigravity: Settings, Model Providers, OpenAI compatible, Base URL %s."
                   % OPENAI_BASE,
    "cline": "In Cline: API Provider OpenAI Compatible, Base URL %s, any API key." % OPENAI_BASE,
    "copilot": "In Copilot Chat: set github.copilot.chat.byok.openAIBaseUrl to %s." % OPENAI_BASE,
    "windsurf": "In Windsurf: Settings, Model Providers, OpenAI compatible, Base URL %s."
                % OPENAI_BASE,
    "cursor": "In Cursor: Settings, Models, Override OpenAI Base URL with %s." % OPENAI_BASE,
}


def vscode_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Code" / "User"
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        return Path(base) / "Code" / "User" if base else None
    return Path.home() / ".config" / "Code" / "User"


def token():
    return store.local_key()


def wire_claude(out):
    path = Path.home() / ".claude" / "settings.json"
    env = {"ANTHROPIC_BASE_URL": BASE, "ANTHROPIC_AUTH_TOKEN": token(),
           "ANTHROPIC_DEFAULT_SONNET_MODEL": store.model_for("anthropic")}
    out.append((str(path), put(path, ["env"], env)))
    cfg = Path.home() / ".claude.json"
    out.append((str(cfg), put(cfg, ["mcpServers", "devgraft-gateway"],
                              {"type": "http", "url": MCP_URL})))


def wire_codex(out):
    path = Path.home() / ".codex" / "config.toml"
    body = ('model_provider = "devgraft"\n\n[model_providers.devgraft]\n'
            'name = "devgraft gateway"\nbase_url = "%s"\nwire_api = "chat"\n'
            'env_key = "DEVGRAFT_API_KEY"' % OPENAI_BASE)
    out.append((str(path), block(path, body, "#", tag="gateway")))


def wire_opencode(out):
    path = Path.home() / ".config" / "opencode" / "opencode.json"
    entry = {"npm": "@ai-sdk/openai-compatible", "name": "devgraft gateway",
             "options": {"baseURL": OPENAI_BASE, "apiKey": token()},
             "models": {store.model_for(store.config().get("provider") or "openai"): {}}}
    out.append((str(path), put(path, ["provider", "devgraft"], entry)))
    out.append((str(path), put(path, ["mcp", "devgraft-gateway"],
                               {"type": "remote", "url": MCP_URL, "enabled": True})))


def wire_gemini(out):
    path = Path.home() / ".gemini" / "settings.json"
    out.append((str(path), put(path, ["mcpServers", "devgraft-gateway"],
                               {"httpUrl": MCP_URL, "timeout": 30000})))


def wire_cursor(out):
    path = Path.home() / ".cursor" / "mcp.json"
    out.append((str(path), put(path, ["mcpServers", "devgraft-gateway"],
                               {"url": MCP_URL})))


def wire_aider(out):
    path = Path.home() / ".aider.conf.yml"
    body = "openai-api-base: %s\nopenai-api-key: %s" % (OPENAI_BASE, token())
    out.append((str(path), block(path, body, "#", tag="gateway")))


def wire_zed(out):
    path = Path.home() / ".config" / "zed" / "settings.json"
    out.append((str(path), put(path, ["language_models", "openai", "api_url"], OPENAI_BASE)))


def wire_copy(out, name):
    out.append((COPY[name], "copy"))


WIRERS = {"claude": wire_claude, "codex": wire_codex, "opencode": wire_opencode,
          "gemini": wire_gemini, "antigravity": wire_gemini, "cursor": wire_cursor,
          "aider": wire_aider, "zed": wire_zed}


def configure(name):
    """Returns [(target, action)] where action is create, update, skip, copy, or a refusal."""
    out = []
    if name == "all":
        for tool in TOOLS:
            out.extend(configure(tool))
        return out
    if name not in TOOLS:
        return [(name, "skip (unknown tool)")]
    fn = WIRERS.get(name)
    if fn is None:
        wire_copy(out, name)
        return out
    fn(out)
    if name in COPY:
        wire_copy(out, name)
    return out


def env_for(extra=None):
    """In-memory environment for `devgraft run`: nothing is written to disk."""
    env = dict(os.environ)
    env.update({"OPENAI_BASE_URL": OPENAI_BASE, "OPENAI_API_BASE": OPENAI_BASE,
                "ANTHROPIC_BASE_URL": BASE, "ANTHROPIC_AUTH_TOKEN": token(),
                "OPENAI_API_KEY": token(), "DEVGRAFT_API_KEY": token(),
                "DEVGRAFT_GATEWAY": BASE})
    env.update(extra or {})
    return env


def launch(name, argv):
    import subprocess
    cmd = LAUNCH.get(name)
    if not cmd:
        return 2, "devgraft run supports: %s" % ", ".join(sorted(LAUNCH))
    try:
        return subprocess.call(cmd + list(argv), env=env_for()), ""
    except OSError as err:
        return 127, "%s is not on PATH (%s)" % (cmd[0], err)
