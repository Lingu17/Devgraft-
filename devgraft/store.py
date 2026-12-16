"""Shared state for the gateway: config, provider keys, guardrail toggles, and telemetry.

Keys live in ~/.devgraft/config.json with 0600 on POSIX. That is file-permission privacy,
not encryption: anything running as this user can read them, same as every other CLI key file.
"""
import json
import os
import secrets
import stat
import threading
import time
from pathlib import Path

HOME = Path(os.environ.get("DEVGRAFT_HOME") or Path.home() / ".devgraft")
CFG = HOME / "config.json"
TELEMETRY = HOME / "telemetry.json"
PORT = 20129
LOCK = threading.Lock()
GUARDRAILS = {"code_diet": True, "anti_loop": True, "redact": True, "auto_spec": True}
COUNTERS = {"requests": 0, "tokens_in": 0, "tokens_saved": 0, "findings": 0, "fallbacks": 0,
            "errors": 0, "blocked_secrets": 0}
UPSTREAMS = {
    "ollama": {"base": "http://localhost:11434/v1", "env": "", "model": "qwen2.5-coder:7b",
               "free": True, "style": "openai"},
    "gemini": {"base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "env": "GEMINI_API_KEY", "model": "gemini-2.5-flash", "free": True,
               "style": "openai"},
    "groq": {"base": "https://api.groq.com/openai/v1", "env": "GROQ_API_KEY",
             "model": "llama-3.3-70b-versatile", "free": True, "style": "openai"},
    "openrouter": {"base": "https://openrouter.ai/api/v1", "env": "OPENROUTER_API_KEY",
                   "model": "meta-llama/llama-3.3-70b-instruct", "free": True, "style": "openai"},
    "anthropic": {"base": "https://api.anthropic.com", "env": "ANTHROPIC_API_KEY",
                  "model": "claude-sonnet-4-5", "free": False, "style": "anthropic"},
    "openai": {"base": "https://api.openai.com/v1", "env": "OPENAI_API_KEY",
               "model": "gpt-4o-mini", "free": False, "style": "openai"},
}
ORDER = ["ollama", "gemini", "groq", "openrouter", "anthropic", "openai"]
START = time.time()


def read_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return dict(fallback)
    return data if isinstance(data, dict) else dict(fallback)


def write_json(path, data):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    if os.name == "posix":
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def config():
    cfg = read_json(CFG, {})
    cfg.setdefault("providers", {})
    rails = dict(GUARDRAILS)
    rails.update(cfg.get("guardrails") or {})
    cfg["guardrails"] = rails
    return cfg


def save(cfg):
    with LOCK:
        write_json(CFG, cfg)
    return cfg


def local_key():
    """One token per install, so a tool pointed at the gateway can be told apart from a stray client."""
    cfg = config()
    key = cfg.get("local_key")
    if key:
        return key
    key = "devgraft-local-" + secrets.token_hex(16)
    cfg["local_key"] = key
    save(cfg)
    return key


def key_for(name, cfg=None):
    cfg = cfg or config()
    entry = (cfg.get("providers") or {}).get(name) or {}
    if entry.get("key"):
        return entry["key"]
    if cfg.get("provider") == name and cfg.get("key"):
        return cfg["key"]
    env = UPSTREAMS.get(name, {}).get("env")
    return os.environ.get(env, "") if env else ""


def model_for(name, cfg=None):
    cfg = cfg or config()
    entry = (cfg.get("providers") or {}).get(name) or {}
    return entry.get("model") or UPSTREAMS[name]["model"]


def ready(cfg=None):
    """Providers usable right now: a key on file or in the environment, or a live Ollama."""
    cfg = cfg or config()
    out = []
    for name in ORDER:
        if name == "ollama":
            if (cfg.get("providers") or {}).get("ollama", {}).get("enabled"):
                out.append(name)
            continue
        if key_for(name, cfg):
            out.append(name)
    return out


def counters():
    data = read_json(TELEMETRY, COUNTERS)
    for key, val in COUNTERS.items():
        data.setdefault(key, val)
    return data


def bump(**kw):
    with LOCK:
        data = read_json(TELEMETRY, COUNTERS)
        for key, val in kw.items():
            data[key] = int(data.get(key, 0)) + int(val)
        data["updated"] = int(time.time())
        write_json(TELEMETRY, data)
        return data


def rails():
    return config()["guardrails"]
