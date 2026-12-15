# Changelog

All notable changes to devgraft. Dates are UTC. Created by Lingraj.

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
