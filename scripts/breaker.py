"""Two strikes on one strategy, then it is banned for the rest of the task.

A second identical failure is evidence the approach is wrong, not that the attempt was
unlucky. Counting strikes in a file rather than in the conversation is what makes the
ban survive a compaction, a new session, or an agent that has forgotten it already tried.
"""
import argparse
import audit
import failure_memory
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
DB = HOME / "strikes.db"
LIMIT = 2
# scope is the command and file without the error class. The signature is what a strike
# is counted against; the scope is what `clear --cmd` can name without knowing the error.
SCHEMA = ("CREATE TABLE IF NOT EXISTS strikes ("
          "repo_root TEXT, signature TEXT, scope TEXT, count INTEGER, last_error TEXT, "
          "updated_at TEXT, PRIMARY KEY (repo_root, signature))")
CLASS = re.compile(r"\b([A-Z][A-Za-z0-9_]*(?:Error|Exception|Fault|Timeout))\b")
ERRNO = re.compile(r"\b(E[A-Z]{3,})\b")


def repo_key(dest=None):
    """One repo reached by two paths is one repo: resolve, and fold case where it is blind."""
    root = str(Path(dest or ".").resolve())
    return os.path.normcase(root) if os.name == "nt" else root


def error_class(text):
    """The class is the stable part. Messages carry line numbers and paths that drift."""
    text = (text or "").strip()
    found = CLASS.search(text) or ERRNO.search(text)
    if found:
        return found.group(1)
    head = re.sub(r"\s+", " ", text.split("\n")[0])[:60].strip().lower()
    return head or "unknown"


def target(name):
    """A command is its shape, not its arguments: paths and ids differ on every run."""
    name = re.sub(r"\s+", " ", (name or "").strip())
    return os.path.normcase(name) if os.name == "nt" else name


def digest(*parts):
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def signature(cmd, where, err):
    return digest(target(cmd), target(where or ""), error_class(err))


def scope_of(cmd, where):
    return digest(target(cmd), target(where or ""))


def connect():
    """A corrupt ledger is reported, never worked around: a silent reset forgets the ban."""
    try:
        HOME.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        # No ledger means no ban survives, so this fails loudly rather than counting to one
        # forever in memory and letting a banned strategy run again.
        raise SystemExit("breaker: no strike ledger could be opened at %s (%s)"
                         % (DB, err.strerror or err))
    fresh = not DB.exists()
    try:
        cx = sqlite3.connect(str(DB))
        cx.execute(SCHEMA)
    except sqlite3.DatabaseError as exc:
        raise SystemExit("breaker: %s is unreadable (%s). Move it aside to start over."
                         % (DB, exc))
    if fresh and os.name == "posix":
        os.chmod(str(DB), 0o600)
    return cx


def prune(cx):
    """A repo that no longer exists cannot fail again, and its rows grow the file forever."""
    dead = [row[0] for row in cx.execute("SELECT DISTINCT repo_root FROM strikes")
            if not Path(row[0]).is_dir()]
    for root in dead:
        cx.execute("DELETE FROM strikes WHERE repo_root = ?", (root,))
    return len(dead)


def pivot(cmd, err):
    """Banning an approach is only half the move: the other half is finding another one."""
    script = ROOT / "scripts" / "research.py"
    if script.exists() and not os.environ.get("DEVGRAFT_OFFLINE"):
        done = subprocess.run([sys.executable, str(script), "query",
                               "%s %s" % (error_class(err), cmd)],
                              capture_output=True, text=True)
        text = (done.stdout or "").strip()
        if done.returncode == 0 and text:
            print(text)
            return
    print("research is offline, so pivot by hand before the third attempt:")
    print("  1. name the assumption the last two attempts shared")
    print("  2. change library, change strategy, or split the step in two")
    print("  3. restate the task as goal, evidence and steps, and cite a source for each")


def record(args):
    cx = connect()
    root, sig = repo_key(args.dest), signature(args.cmd, args.file, args.error)
    try:
        prune(cx)
        row = cx.execute("SELECT count FROM strikes WHERE repo_root = ? AND signature = ?",
                         (root, sig)).fetchone()
        count = (row[0] if row else 0) + 1
        cx.execute("INSERT OR REPLACE INTO strikes VALUES (?, ?, ?, ?, ?, ?)",
                   (root, sig, scope_of(args.cmd, args.file), count,
                    (args.error or "")[:500],
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        cx.commit()
    finally:
        cx.close()
    if count < LIMIT:
        print("STRIKE %d/%d: one corrected retry allowed" % (count, LIMIT))
        return 0
    print("STRIKE %d/%d: BLOCKED - identical strategy banned. Triggering research pivot."
          % (count, LIMIT))
    audit.log_event("breaker", root, "blocked",
                    "%s / %s" % (target(args.cmd), error_class(args.error)))
    failure_memory.record_lesson(error_class(args.error), args.file or target(args.cmd),
                                 "banned after two identical failures, change the approach")
    pivot(args.cmd, args.error)
    return 2


def clear(args):
    """Clearing is by command, because the caller fixing it does not know the error class."""
    cx = connect()
    root = repo_key(args.dest)
    try:
        prune(cx)
        if args.all:
            gone = cx.execute("DELETE FROM strikes WHERE repo_root = ?", (root,)).rowcount
        else:
            gone = cx.execute("DELETE FROM strikes WHERE repo_root = ? AND scope = ?",
                              (root, scope_of(args.cmd, args.file))).rowcount
        cx.commit()
    finally:
        cx.close()
    print("cleared %d strike record(s)" % gone)
    return 0


def report(args):
    cx = connect()
    root = repo_key(args.dest)
    try:
        prune(cx)
        cx.commit()
        rows = cx.execute("SELECT count, last_error, updated_at FROM strikes "
                          "WHERE repo_root = ? ORDER BY updated_at DESC",
                          (root,)).fetchall()
    finally:
        cx.close()
    if not rows:
        print("no strikes on record for %s" % root)
        return 0
    blocked = sum(1 for row in rows if row[0] >= LIMIT)
    print("%d strategy signature(s) on record, %d banned" % (len(rows), blocked))
    for count, err, when in rows:
        state = "BANNED" if count >= LIMIT else "warned"
        print("  %s %d/%d  %s  %s" % (state, count, LIMIT, when,
                                      error_class(err)))
    return 0


def build(argv):
    ap = argparse.ArgumentParser(prog="breaker.py", description="two strikes, then pivot")
    ap.add_argument("--dest", default="")
    sub = ap.add_subparsers(dest="action")
    rec = sub.add_parser("record", help="count a failure against its strategy")
    rec.add_argument("--cmd", required=True)
    rec.add_argument("--error", required=True)
    rec.add_argument("--file", default="")
    out = sub.add_parser("clear", help="forgive a strategy that has been corrected")
    out.add_argument("--cmd", default="")
    out.add_argument("--file", default="")
    out.add_argument("--all", action="store_true")
    sub.add_parser("status", help="show what is banned in this repository")
    return ap.parse_args(argv[1:])


def main(argv):
    args = build(argv)
    if args.action == "record":
        return record(args)
    if args.action == "clear":
        if not args.cmd and not args.all:
            print("breaker: clear needs --cmd or --all", file=sys.stderr)
            return 2
        return clear(args)
    if args.action == "status":
        return report(args)
    print("usage: breaker.py record --cmd C --error E [--file F] | clear --cmd C | status",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
