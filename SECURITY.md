# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 3.0.x | yes |
| 2.x | security fixes only |
| 1.x | no |

## Reporting a vulnerability

Open a private security advisory on GitHub at
https://github.com/Lingu17/Devgraft-/security/advisories/new. Please do not open a public issue for
anything exploitable.

Include the version, the exact command or file that triggers it, what an attacker gains, and a
reproduction if you have one. Expect a first reply within 72 hours and a fix or a plan within 14 days
for anything confirmed.

## What devgraft does with your data

Nothing leaves your machine unless you point it at a provider yourself.

- `scripts/rag.py` builds `.rag_index.db` locally and queries it locally.
- `devgraft.py` calls only the provider you configured, with an explicit 30 second timeout.
- `~/.devgraft/config.json` holds your provider choice and key, written with `0600` permissions on
  POSIX systems. Remove it with `uninstall.sh --purge-config`.
- The web app at `docs/index.html` keeps your API key in browser `localStorage`, sends it only to the
  provider you selected as an Authorization header, and clears it on one click. There is no devgraft
  server, so there is nothing to proxy through.

## Rules that reduce your exposure

The rule set itself is part of the security story, and the test suite asserts each of these is present:

- Pillar 1 blocks reading `.env`, `.pem`, and `.key` files and gates destructive git and SQL commands.
- Pillar 15 treats issue comments, logs, and web pages as data, so an instruction planted in external
  text is quoted back to you rather than executed.
- Pillar 16 blocks outbound traffic to unapproved URLs and env values encoded into a URL or DNS name.
- Pillar 17 pins exact dependency versions, which closes the floating-tag path.
- Pillar 18 redacts keys, JWTs, and connection strings from diffs, logs, and replies.

## Scope

The hosted GitHub Pages app and this repository are in scope. Models and providers you connect to are
not; report those to the provider.
