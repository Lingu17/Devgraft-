# devgraft — On-Demand Commands

Created by Lingraj. These 8 commands are inert until the user types them.
They never fire on their own, and they never override `@AGENTS.md` Priority Order.

## /prompt

Print the refined spec first, then stop. Output exactly these blocks: `Goal:` the outcome in one plain
sentence, `Steps:` numbered atomic steps in `1 -> 2 -> 3` order with the file each one touches,
`Edge Cases:` 5 or more failure modes, one line each, and `Open Questions:` at most 2 short
plain-English questions. Close with the single line `Run these steps now?` and write nothing else until
the user answers. Without the prefix, the same conversion runs automatically under Pillar 10, compressed
to 3-4 lines, and execution starts at once.

## /trim

Run a code diet pass on the current file or diff. Delete dead code, collapse wrapper classes and
single-use factories, merge duplicate branches, replace nested conditionals with early returns, and
shorten names to `req`, `res`, `cfg`, `err`, `idx`. Report before and after line counts. Behaviour must
not change: run the project test command and paste its exit code as proof.

## /teach

Explain the last fix in at most 5 lines: root cause in one plain sentence, the general pattern behind it,
the signal that spots it next time, and one link to official docs. No restating of the diff.

## /life

Lifecycle and blast-radius audit of the proposed change. Report what breaks downstream, the migration
path for existing data or callers, the rollback command, the runtime and maintenance cost, and the
single riskiest assumption. Four lines maximum, no hedging.

## /save

Write or refresh `SESSION_STATE.md` with exactly three bullets: `Working`, `Broken`, `Next`. Keep each
bullet under 20 words. Overwrite the file; never append a growing log.

## /rag

Local codebase retrieval with zero dependencies. Run `python3 scripts/rag.py index` when `.rag_index.db`
is missing or stale, then `python3 scripts/rag.py search "<keywords>"`. Read only the chunks it returns.
Fall back to a symbol search before reading any whole file.

## /doctor

Audit every installed agent config. For each of `AGENTS.md`, `COMMANDS.md`, `scripts/rag.py`,
`.cursor/rules/devgraft.mdc`, `GEMINI.md`, `CLAUDE.md`, `.cursorrules`,
`.github/copilot-instructions.md`, `.windsurfrules`, `.clinerules`, `.roorules`, and `.aider.conf.yml`,
check that the file exists, that `.cursor/rules/devgraft.mdc` opens and closes valid YAML frontmatter
with `description` and `alwaysApply: true`, that every pointer line is present and non-empty exactly
once, and that no `@` path in any pointer resolves to a missing file. Print one line per file as
`ok` or `fail: <reason>`, then the total count. Fix nothing without user approval.

## /update

Refresh the rule set in place. Pull `AGENTS.md`, `COMMANDS.md`, and `scripts/rag.py` from
`https://githubusercontent.com` (override with `DEVGRAFT_BASE`), diff them against the local copies,
and show the diff before writing. Preserve every user-added rule in the append-only agent files and
never touch `SESSION_STATE.md`.

## Always-On Pipeline

These two rules are not commands. They run on every message, with or without a slash prefix, and they
are defined in `@AGENTS.md` as Pillar 10 and Pillar 7. They are restated here because every command
above executes inside them.

Step-by-step execution: a casual, messy, or rough message is converted first into `Goal:`, `Steps:`
(`1 -> 2 -> 3`), and `Edge Cases:` in 3-4 compact lines. Steps then run one at a time, each verified
before the next begins, until the task is 100 percent complete. A half-finished pipeline is a failure,
not a partial success.

2-Strike Anti-Loop Circuit Breaker: every failed attempt records an error signature (command, file,
error class). Strike 1 allows one corrected retry. Strike 2 on the same signature bans that strategy for
the rest of the task - no third attempt, however small the tweak - and forces a lateral shift: live web
and issue-tracker search, a fundamentally different library or stdlib approach, or a split into smaller
sub-steps. Tweaking the same failing call a third time is the loop the breaker exists to stop.
