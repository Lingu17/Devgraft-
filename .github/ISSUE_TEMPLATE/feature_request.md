---
name: Feature request
about: Propose a new pillar, command, or agent target
title: "feat: "
labels: enhancement
assignees: ''
---

## The problem

What goes wrong today, in one or two sentences. A real situation beats a hypothetical one.

## What you want

The rule, command, or integration you are proposing. If it is a pillar, write it as a single
imperative sentence the way the ones in `AGENTS.md` are written.

## Where it belongs

- [ ] A new pillar in `AGENTS.md` and `SYSTEM_PROMPT.md`
- [ ] A new slash command in `COMMANDS.md`
- [ ] A new agent target in `install.sh` and `install.ps1`
- [ ] The CLI (`devgraft.py`) or the MCP server (`mcp/server.py`)
- [ ] The web app (`docs/index.html`)

## Cost

`AGENTS.md` is capped at 75 lines and loads on every request, so a new pillar has to earn its line.
Say what it replaces or why it is worth the tokens.

## How it would be verified

Name the assertion you would add to `tests/verify.py`. A rule nothing checks tends to drift.

## Alternatives you considered

Including doing nothing.
