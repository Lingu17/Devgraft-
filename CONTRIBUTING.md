# Contributing to devgraft

Thanks for taking the time. The bar here is simple: every change ships with proof it works.

## Before you open a pull request

Run the suite. It has to pass with exit code 0, no exceptions:

```bash
python3 tests/verify.py
```

The suite installs into 51 generated sandbox projects under `/tmp`, exercises the RAG engine, reruns
the installer ten times per project, audits every URL and markup file, and writes
`VERIFICATION_REPORT.md`. It cleans up after itself.

## The rules apply to contributors too

devgraft is a rule set, so the repository follows its own rules and the test suite enforces them:

- No emojis, no divider banners, no step comments, no stub markers in any tracked file.
- No AI buzzwords from the Pillar 8 list outside a backtick-quoted specification.
- Python standard library only. A pull request adding a dependency will be closed.
- LF line endings, a trailing newline, and plain ASCII in every tracked file.
- `.gitattributes` forces LF on checkout. A CRLF shell script dies under bash on Windows.
- `AGENTS.md` stays at or under 78 lines. It is loaded on every request, so lines cost real money.

## Adding a pillar or a command

1. Add it to `AGENTS.md` and `SYSTEM_PROMPT.md` with the same title in both.
2. Define the command in `COMMANDS.md` under a `## /name` heading.
3. Add the row to the tables in `README.md`.
4. Add assertions to `tests/verify.py`. Cross-file parity is checked both ways, so a command named in
   one file and missing from another fails the build.

## Changing the installer

Add a sandbox scenario to `base_projects()` in `tests/verify.py` that covers the case you care about.
Every scenario is installed into, checked, and then reinstalled ten times to prove idempotency.

## Commit messages

Lowercase imperative, one line, naming the behavior that changed:

```text
fix: handle a missing trailing newline in .clinerules
```

Not a file inventory, not a changelog entry.

## Reporting bugs

Use the issue templates in `.github/ISSUE_TEMPLATE/`. A reproduction beats a description: the exact
command, the exit code, and the first failing line of output.

## License

By contributing you agree your work is released under the MIT License in `LICENSE`.
