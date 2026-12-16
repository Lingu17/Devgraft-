# Privacy

devgraft is stateless. The edge server answers a request and forgets it.

## What is stored

Nothing. There is no database, no account, no session store, and no analytics. The server keeps no
copy of anything you send it, and there is no identifier that would let it recognise you on a later
request.

## What is sent

When your AI app calls a devgraft tool, the text you pass to that tool travels to the edge server
so it can be answered. Two of the four tools work on the text alone and send it nowhere else:

- `devgraft_human` reads a draft and returns the words to replace.
- `devgraft_guard` reads a snippet and returns the AI fingerprints it found.
- `devgraft_spec` reads a rough request and returns a Goal, Steps and Edge Cases block.

`devgraft_research` is the exception. It forwards your query to two public endpoints, Wikipedia
search and the GitHub issue search API, and returns the links they give back. Those services see
the query and apply their own policies. No key is used and no account is involved.

## What the server logs

Cloudflare, which runs the edge, records the request metadata every HTTP service records: time,
path, status code and the network address the request came from. That data belongs to Cloudflare's
platform logging and is not read, exported or combined with anything by devgraft.

## The local gateway

If you run devgraft on your own machine instead, nothing leaves it except the provider call you
configured. Your API keys live in `~/.devgraft/config.json` with owner-only permissions, and the
gateway strips keys, tokens and connection strings out of every request before it goes upstream.

## Children

devgraft is a developer tool and is not directed at anyone under 13.

## Changes

Material changes are recorded in `CHANGELOG.md` with the release that made them.

## Contact

Open an issue at https://github.com/Lingu17/Devgraft-/issues.
