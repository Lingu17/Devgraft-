# Changelog

All notable changes to devgraft. Dates are UTC. Created by Lingraj.

## v7.0.0 - 2026-12-16

Added
- Local AI gateway on `http://localhost:20129`: a zero-dependency `http.server` that proxies
  OpenAI (`/v1/chat/completions`, `/v1/models`) and Anthropic (`/v1/messages`) traffic, injects the
  rule set as a system message, compresses repeated context, redacts secrets outbound, and falls
  through to the next configured provider when a free tier rate-limits.
- Web dashboard at `/`: live telemetry, provider and key manager, one-click connectors for eleven
  tools, and switches for each guardrail. No framework, no CDN, works offline.
- MCP over Streamable HTTP at `/mcp`, sharing the ten tools with the stdio server
  (`devgraft --mcp`).
- `devgraft` with no arguments starts the gateway and opens the dashboard. New `devgraft serve`,
  `configure <tool>`, `run <tool>`, and a gateway-aware `doctor`.
- `devgraft` python package with the rule documents embedded as base64, `devgraft wire` for global
  agent configuration, `.claude-plugin/marketplace.json`, npm and Homebrew wrappers, and a
  Dockerfile.

Changed
- The default install writes to `~/.devgraft` and leaves the working directory untouched. The old
  project sync stays available behind `--project` and `--dest DIR`.
- The dashboard ships light only. The 3D studio at `docs/index.html` is unchanged.

Fixed
- Git Bash handed native Windows Python an MSYS path and a colon separator, so the silent wire step
  after `curl | bash` configured nothing. Paths now convert with `cygpath -w`.

## v6.0.0 - 2026-12-15

Added
- `scripts/context_pack.py`: one deduplicated bundle of top RAG chunks, cross-file callers, and the
  matching test file under a 1,200 token budget, wired as `devgraft pack` and `devgraft_context_pack`.
- `scripts/diff_oracle.py`: pre-edit and post-edit AST signature diff against `HEAD`, non-zero when a
  breaking change still has callers outside the change.
- `scripts/lessons.py`: cross-project lesson memory in `~/.devgraft/lessons.db`, wired as
  `devgraft learn` and `devgraft recall` and `devgraft_recall_lessons`.
- Pillar 38, zero-quota local offload, subagent delegation, and free-first model routing.
- `fast_model` and `deep_model` in `~/.devgraft/config.json`, defaulting to zero-cost tiers.

Changed
- `scripts/verify_edit.py` runs guard, then the signature oracle, then the suite twice.
- `install.sh`, `install.ps1`, and `uninstall.sh` carry the three new scripts.
- `install.sh` and `uninstall.sh` normalize Windows paths, so Git Bash installs land where they should.

## v3.0.0 - 2026-12-15

Added
- `devgraft.py`, a standalone CLI with `setup`, `run`, `trim`, `human`, `doctor`, `status`, and `help`.
  Standard library only, 30 second timeouts on every outbound call.
- Provider auto-detection in this order: local Ollama, Gemini, Groq, OpenRouter, Anthropic, OpenAI.
  Config lands in `~/.devgraft/config.json` with `0600` permissions on POSIX.
- `mcp/server.py`, a zero-dependency stdio MCP server speaking JSON-RPC 2.0 with four tools:
  `devgraft_rag_search`, `devgraft_doctor`, `devgraft_get_rules`, `devgraft_save_state`.
- `pyproject.toml` with a `devgraft` console script and no runtime dependencies.
- `uninstall.sh` and `uninstall.ps1` with `--dest` and `--purge-config`.
- `FAQ.md`, `CONTRIBUTING.md`, `SECURITY.md`, and GitHub issue templates.

Changed
- `install.sh` and `install.ps1` now also install `devgraft.py` and `mcp/server.py`, and drop a CLI
  wrapper into `~/.local/bin/devgraft` or `%USERPROFILE%\.devgraft\bin\devgraft.cmd`.
- `README.md` rebuilt around the four isometric SVGs with a 30 second quick start.

## v2.1.0 - 2026-12-15

Added
- Pillar 31 Human Document Craft Mode, plus Pillars 32 to 35: error-log truncation, flaky-test 2x
  verification, the N+1 query radar, and the HTTP timeout radar.
- `/pr` and `/human` commands.
- `install.ps1` for native Windows PowerShell, and full mobile, tablet, and desktop responsiveness in
  the web app with touch handling and an OS-aware install switcher.
- Four animated isometric SVGs in `assets/` and a URL linter in the test suite.

## v2.0.0 - 2026-12-15

Added
- Pillars 15 to 29: untrusted-text quarantine, exfiltration lock, version pinning, secret redaction,
  schema drift radar, decision log, migration guard, config rollback, runtime grounding, negative
  tests, spec-drift sync, `ONCALL_NOTE`, and the staff engineer review gates.
- Pillar 30, the real-time anti-drift watchdog.
- Eight more commands: `/audit`, `/review`, `/quiz`, `/sweep`, `/ticket`, `/standup`, `/postmortem`,
  `/budget`.
- End-to-end wiring audit and the interactive 3D studio at `docs/index.html`.

## v1.0.0 - 2026-12-15

Added
- The first 14 pillars, 8 slash commands, the safe-append installer, the zero-dependency SQLite FTS5
  RAG engine, measured benchmarks, and the automated verification suite.
