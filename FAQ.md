# devgraft FAQ

## What does devgraft actually do?

It writes one `AGENTS.md` and one `COMMANDS.md` into your repository, then points every coding agent you
already use at those two files. Instead of ten drifting rule files, you maintain one.

## Does it cost anything?

No. The rule set is two markdown files. The CLI runs against whatever provider you already have,
including a fully local Ollama model, so the floor is zero dollars and zero network calls.

## Will it overwrite the rules I wrote myself?

No. The installer appends a single pointer line and matches it whole-line first, so running it ten
times leaves exactly one. `uninstall.sh` removes that line and leaves everything else untouched. Both
behaviors are asserted in `tests/verify.py` across 51 generated sandbox projects.

## Which agents are supported?

Codex, Claude Code, Gemini CLI, Cursor, GitHub Copilot, Windsurf, Cline, Roo Code, and Aider, plus any
agent that reads `AGENTS.md` from the repository root. ChatGPT, Gemini, and Claude web chats use
`SYSTEM_PROMPT.md`.

## Why not a VS Code extension or a hosted service?

Both add a dependency and a trust boundary. devgraft is files on disk and standard-library Python, so
it works offline, in CI, and inside a corporate network with no egress.

## Does the local RAG index send my code anywhere?

No. `scripts/rag.py` builds a SQLite FTS5 index in `.rag_index.db` on your machine and queries it
locally. Nothing leaves the process.

## What happens if the Three.js CDN is blocked?

The web app falls back to a Canvas 2D background and every module keeps working. That path is tested,
not assumed.

## How do I use it with an MCP client?

Point your client at `mcp/server.py`. It speaks JSON-RPC 2.0 over stdin and stdout with no pip install,
and exposes `devgraft_rag_search`, `devgraft_doctor`, `devgraft_get_rules`, and `devgraft_save_state`.

## My agent still ignores the rules. What now?

Run `python3 devgraft.py doctor`. It checks every agent config for a present pointer line and valid
Cursor frontmatter, prints `PASS` or `FAIL` per target, and exits non-zero when something is wrong.
A Cursor rule file without YAML frontmatter is the usual cause.

## How do I remove it?

`bash uninstall.sh --dest .` on macOS and Linux, or `.\uninstall.ps1 -Dest .` on Windows. Add
`--purge-config` to also drop `~/.devgraft` and the CLI wrapper.
