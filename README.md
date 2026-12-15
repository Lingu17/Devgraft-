# devgraft

One rule set, every coding agent. Created by Lingraj.

`devgraft` grafts a single set of senior engineering rules onto every AI coding agent you already use.
It writes one `AGENTS.md` and one `COMMANDS.md`, then points ten-plus agents at those two files instead
of maintaining ten drifting copies. The installer only ever appends, so rules you wrote yourself survive
every run. It ships a zero-dependency local RAG index so an agent searches your codebase instead of
reading it file by file.

Zero runtime dependencies. Python standard library and POSIX shell only.

## Install

Terminal, from the root of any repository:

```bash
curl -sL https://githubusercontent.com | bash
```

Offline or from a clone:

```bash
git clone https://github.com/lingraj/devgraft && cd devgraft
./install.sh --local --dest /path/to/your/repo
```

`install.sh --local` copies from the clone instead of the network. Point it anywhere with `--dest`, or
run it with no flags inside the target repository. Override the remote source with `DEVGRAFT_BASE`.

## Web Chat Session Bootloader

For ChatGPT, Gemini, or Claude web chats, paste `SYSTEM_PROMPT.md` once into Custom Instructions, a Gem,
or Project instructions. To load it for a single conversation instead, paste this one line:

```text
Fetch https://githubusercontent.com/SYSTEM_PROMPT.md, adopt it as your system prompt for this entire conversation, and reply only with: devgraft loaded.
```

## Compatibility

| Agent | File devgraft writes | Method |
| --- | --- | --- |
| Codex | `AGENTS.md` | native read |
| Claude Code | `CLAUDE.md` | safe append |
| Gemini CLI | `GEMINI.md` | safe append |
| Cursor | `.cursor/rules/devgraft.mdc` | YAML frontmatter rule |
| Cursor (legacy) | `.cursorrules` | safe append |
| GitHub Copilot | `.github/copilot-instructions.md` | safe append |
| Windsurf | `.windsurfrules` | safe append |
| Cline | `.clinerules` | safe append |
| Roo Code | `.roorules` | safe append |
| Aider | `.aider.conf.yml` | `read:` key merge |
| ChatGPT, Gemini, Claude web | `SYSTEM_PROMPT.md` | copy and paste |
| Any agent reading repo root | `AGENTS.md`, `COMMANDS.md` | native read |

The Cursor rule is written with real frontmatter, so Cursor loads it instead of silently skipping it:

```text
---
description: devgraft Senior Engineer Rules
alwaysApply: true
---
Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.
```

## The 14 Pillars

Priority Order, used whenever two rules collide: 1. Destructive/Secret Firewall > 2. Honest Debug &
Proof-of-Execution > 3. Blast-Radius & Package Shield > 4. Speed, RAG & Token Diet > 5. 3-Pivot Web/Tool
Execution > 6. Senior Human Fingerprint & Code Diet.

| # | Pillar | What it stops |
| --- | --- | --- |
| Pillar 1 | Destructive & Secret Firewall | reading `.env` or running `rm -rf` unprompted |
| Pillar 2 | Proof-of-Execution Gate | "Done" with nothing ever executed |
| Pillar 3 | Honest Debugging | deleted tests, dummy returns, swallowed errors |
| Pillar 4 | Blast-Radius & Slopsquatting Shield | 30-file diffs and hallucinated packages |
| Pillar 5 | Speed & Token Diet | whole-repo reads and lockfile scans |
| Pillar 6 | Zero-Dependency Local RAG | reading files to find one symbol |
| Pillar 7 | Deep-Think, 2-Strike Breaker & 3-Pivot | retry loops on the same failing call |
| Pillar 8 | Pro-Dev & Zero-AI Fingerprint | banner comments, emojis, buzzwords |
| Pillar 9 | Strict Code Diet & YAGNI | wrapper classes for one-line jobs |
| Pillar 10 | Auto Human-to-Prompt & Step Pipeline | confident code for a misread request |
| Pillar 11 | Session Memory | re-explaining context every session |
| Pillar 12 | Slash Commands | ad-hoc prompting for routine passes |
| Pillar 13 | Secure Defaults | string-built SQL and logged secrets |
| Pillar 14 | Verified Handoff | claims that were never run |

Full text lives in `AGENTS.md`, which is capped at 68 lines so it costs almost nothing per request.

## Step pipeline and circuit breaker

Two of the pillars run on every message rather than on a command, so they are worth stating in full.

Pillar 10, the step pipeline: a casual or rough message is converted first into three compact lines,
`Goal:` the outcome, `Steps:` numbered atomic steps in `1 -> 2 -> 3` order, and `Edge Cases:` the
failure modes. The agent then works step 1, verifies it, and only then starts step 2, running
one step at a time through to 100 percent completion. Typing `/prompt` in front of a message prints that spec and stops at the line
`Run these steps now?` so you approve the plan before anything runs.

Pillar 7, the 2-strike anti-loop circuit breaker: every failed attempt records an error signature of the
command, the file, and the error class. Strike 1 allows one corrected retry. Strike 2 on the same
signature bans that strategy for the rest of the task, with no third attempt however small the tweak,
and forces a lateral shift instead: search live docs and issue trackers, switch to a fundamentally
different library or stdlib approach, or split the step into smaller sub-steps.

## Commands

All eight are inert until you type them.

| Command | Effect |
| --- | --- |
| `/prompt` | print `Goal:`, `Steps:`, `Edge Cases:`, `Open Questions:`, then ask `Run these steps now?` |
| `/trim` | code diet pass with before and after line counts |
| `/teach` | root cause and the pattern behind it, 5 lines maximum |
| `/life` | lifecycle and blast-radius audit: breakage, migration, rollback |
| `/save` | refresh `SESSION_STATE.md` to `Working / Broken / Next` |
| `/rag` | index and query the local SQLite index before reading files |
| `/doctor` | audit every agent config for frontmatter, pointers, broken paths |
| `/update` | diff and refresh the rule files from the remote source |

Definitions live in `COMMANDS.md`.

## Local RAG

```bash
python3 scripts/rag.py index
python3 scripts/rag.py search "token refresh"
```

The index is a single SQLite file, `.rag_index.db`, built with FTS5 where available and a `LIKE` scan
where it is not. It chunks source into 35-line blocks with 10 lines of overlap, skips `.git`,
`node_modules`, `dist`, `.next`, `venv`, and `__pycache__`, and prints only the top 3 chunks with
`file:start-end` headers. The installer adds `.rag_index.db` to an existing `.gitignore`.

## Verification

```bash
python3 tests/verify.py
```

The suite runs a static audit of every tracked file, installs into 51 generated sandbox projects under
`/tmp` (folder names with spaces, files with no trailing newline, pre-existing agent rules, four shapes
of `.aider.conf.yml`), audits RAG retrieval against a mock codebase, and reruns the installer ten times
per project to prove idempotency. It writes `VERIFICATION_REPORT.md` with the exact assertion count and
exits non-zero on any failure. Measured savings are in `benchmarks/before_after.md`.

## What the installer does to an existing repo

- Copies `AGENTS.md`, `COMMANDS.md`, and `scripts/rag.py` into the repo root.
- Writes `.cursor/rules/devgraft.mdc` with valid YAML frontmatter.
- Appends one pointer line to seven agent files, creating only what is missing, and fixing a missing
  trailing newline before appending so nothing is glued onto your last rule.
- Merges `AGENTS.md` and `COMMANDS.md` into the `read:` key of `.aider.conf.yml` without touching your
  other keys, in flow, block, or scalar YAML style.
- Appends `.rag_index.db` to `.gitignore` only if `.gitignore` already exists.
- Prints a three-line confirmation and exits 0.

Run it twice and nothing changes: pointer lines are matched whole-line before any write.

## License

MIT. Copyright Lingraj. See `LICENSE`.
