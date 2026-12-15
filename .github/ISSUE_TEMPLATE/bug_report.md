---
name: Bug report
about: Something devgraft does is wrong or broken
title: "fix: "
labels: bug
assignees: ''
---

## What happened

One or two sentences. What you ran, what came back.

## Reproduction

The exact command and the first failing line of output. Trim long logs to the first failing stack frame
and the root error line.

```text
$ python3 tests/verify.py
```

## Expected

What should have happened instead.

## Environment

- devgraft version:
- OS and version:
- Python version (`python3 --version`):
- Agent or client (Cursor, Claude Code, Codex, Aider, web app):
- Install path used (`install.sh`, `install.ps1`, `--local`, manual):

## Checks already run

- [ ] `python3 tests/verify.py` and the exit code it gave
- [ ] `python3 devgraft.py doctor` and which targets reported FAIL
- [ ] Confirmed the repository is on the latest `main`

## Anything else

Config files you changed by hand, a corporate proxy, an offline environment, anything unusual. Do not
paste API keys, tokens, or the contents of `.env`.
