"""A verification record that cannot be written by hand.

The ledger is a plain JSON file in the user's home directory, so anything that can edit a
file can claim a pass it never earned. Each record is signed with a key kept beside it, and
a record whose signature does not recompute is reported as tampered rather than trusted.

This stops forgery and accidental editing, not an attacker who already has the key. Nothing
readable by the process that writes it can do more than that.
"""
import hashlib
import hmac
import json
import os
from pathlib import Path

HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
KEY = HOME / "receipt.key"
FIELDS = ("tree_hash", "repo", "assertion_count", "guard_status", "oracle_status", "ts")


class Unwritable(Exception):
    """Raised with a finished sentence, so the caller prints it and exits without a trace."""


def key():
    """One key per home, created on first use and never regenerated silently."""
    try:
        if KEY.exists():
            raw = KEY.read_bytes()
            if len(raw) == 32:
                return raw
        HOME.mkdir(parents=True, exist_ok=True)
        raw = os.urandom(32)
        KEY.write_bytes(raw)
        if os.name == "posix":
            os.chmod(str(KEY), 0o600)
        return raw
    except OSError as err:
        raise Unwritable("verify: no signing key could be written to %s (%s)"
                         % (KEY, err.strerror or err))


def canonical(entry):
    body = {name: entry.get(name) for name in FIELDS}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(entry):
    return hmac.new(key(), canonical(entry), hashlib.sha256).hexdigest()


def valid(entry):
    """compare_digest, because a timing-safe compare costs nothing to use correctly."""
    if not isinstance(entry, dict) or not entry.get("sig"):
        return False
    try:
        return hmac.compare_digest(str(entry["sig"]), sign(entry))
    except Unwritable:
        return False


def tree_hash(files):
    """One digest over every path and content hash the pass was taken against."""
    blob = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
