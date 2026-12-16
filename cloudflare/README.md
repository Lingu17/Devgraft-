# Cloudflare build root

The Worker is one zero-dependency JavaScript file. It is configured from here, not from the
repository root, so the build only ever detects Node.

Cloudflare installs dependencies for every ecosystem it finds in the configured root directory.
With `pyproject.toml` at the repository root it also ran `pip install .`, which the Worker does not
need and which failed in the build image. Pointing the build at this directory removes that step.

Set the Cloudflare build settings to:

| Field | Value |
| --- | --- |
| Root directory | `cloudflare` |
| Build command | `npm ci` |
| Deploy command | `npx wrangler deploy` |

`main` points back at `../worker/index.js`, which stays the single source for the Worker.
