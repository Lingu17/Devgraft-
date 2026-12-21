"""One line per security-relevant event, written outside the repository it describes.

A record kept inside the workspace is a record the same edit can rewrite. This file lives
in the user's home directory, is only ever appended to, and is never read back by the
checks it describes, so weakening a gate still leaves a trace that the gate was weakened.
"""
import json
import os
import time
from pathlib import Path

HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
LOG = HOME / "audit.jsonl"
LIMIT = 400


def log_event(action, repo_root, status, details=""):
    """Best effort by design: an unwritable log must never stop the check that called it."""
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "repo": str(repo_root), "action": str(action), "status": str(status),
             "details": str(details)[:LIMIT]}
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        fresh = not LOG.exists()
        with open(str(LOG), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
        if fresh and os.name == "posix":
            os.chmod(str(LOG), 0o600)
    except OSError:
        return None
    return entry


def entries():
    """Read the log for reporting. A malformed line is skipped, never raised."""
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out
