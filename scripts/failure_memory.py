"""What went wrong before, kept where the next session can still read it.

An agent that forgets its own failures repeats them, and a lesson held only in a
conversation dies with that conversation. These records are small on purpose: an error
class, where it happened, and the one line that fixed it. Nothing here is advice the
caller must take, so a lookup that finds nothing is a normal answer, not an error.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
BOOK = HOME / "failure_lessons.jsonl"
LIMIT = 3
HINT = 160


def home():
    """Resolved per call: a test moves DEVGRAFT_HOME after this module is imported."""
    return Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))


def book():
    return home() / "failure_lessons.jsonl"


def key_for(error_class, file_pattern):
    raw = "%s\0%s" % (norm(error_class), norm(file_pattern))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def norm(text):
    return str(text or "").strip().replace("\\", "/")


def load():
    """A malformed line is skipped, never raised: one bad record must not hide the rest."""
    here = book()
    if not here.is_file():
        return []
    out = []
    try:
        lines = here.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("key"):
            out.append(row)
    return out


def save(rows):
    """None means nothing was written. The caller carries on either way."""
    try:
        here = home()
        here.mkdir(parents=True, exist_ok=True)
        target = book()
        fresh = not target.exists()
        body = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
        target.write_text(body, encoding="utf-8")
        if fresh and os.name == "posix":
            os.chmod(str(target), 0o600)
    except OSError:
        return None
    return len(rows)


def record_lesson(error_class, file_pattern, fix_hint):
    """The same failure in the same place is one lesson learned harder, not two lessons."""
    name = key_for(error_class, file_pattern)
    rows = load()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for row in rows:
        if row.get("key") == name:
            row["count"] = int(row.get("count") or 0) + 1
            row["last_ts"] = stamp
            if fix_hint:
                row["fix_hint"] = str(fix_hint)[:HINT]
            return row if save(rows) is not None else None
    fresh = {"key": name, "error_class": norm(error_class), "file_pattern": norm(file_pattern),
             "fix_hint": str(fix_hint or "")[:HINT], "count": 1, "last_ts": stamp}
    rows.append(fresh)
    return fresh if save(rows) is not None else None


def relevance(row, wanted):
    """Exact path beats a prefix, a prefix beats nothing, and count breaks the tie."""
    where = row.get("file_pattern") or ""
    if not where:
        return 0
    best = 0
    for path in wanted:
        if path == where:
            best = max(best, 3)
        elif path.startswith(where) or where.startswith(path):
            best = max(best, 2)
    return best


def top_lessons(paths, limit=LIMIT):
    """At most `limit` lines. A lookup that matches nothing returns nothing, not a guess."""
    wanted = [norm(p) for p in (paths or []) if norm(p)]
    scored = []
    for row in load():
        score = relevance(row, wanted) if wanted else 1
        if score:
            scored.append((score, int(row.get("count") or 0), row))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [line_for(row) for _, _, row in scored[:max(0, limit)]]


def line_for(row):
    return "%s in %s (seen %dx): %s" % (row.get("error_class") or "unknown",
                                        row.get("file_pattern") or "anywhere",
                                        int(row.get("count") or 0),
                                        row.get("fix_hint") or "no fix recorded")


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("-")]
    if args and args[0] == "record":
        row = record_lesson(*(args[1:4] + [""] * (4 - len(args[1:4])))[:3])
        print("recorded" if row else "lesson could not be written to %s" % book())
        return 0 if row else 1
    lines = top_lessons(args)
    if not lines:
        print("no lessons recorded for %s" % (", ".join(args) if args else "this project"))
        return 0
    for line in lines:
        print("- %s" % line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
