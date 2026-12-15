#!/usr/bin/env python3
"""Cross-project lesson memory: verified fixes written once and recalled in every later repo."""
import os, sqlite3, stat, sys
from pathlib import Path

HOME = Path.home() / ".devgraft"
DB = HOME / "lessons.db"
TOP = 5
SCHEMA = ("CREATE TABLE IF NOT EXISTS lessons(tag TEXT, fix TEXT, repo TEXT, "
          "ts TEXT DEFAULT CURRENT_TIMESTAMP)")


def connect():
    HOME.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(str(DB))
    cx.execute(SCHEMA)
    cx.execute("CREATE INDEX IF NOT EXISTS lessons_tag ON lessons(tag)")
    if os.name == "posix" and DB.exists():
        DB.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return cx


def add(tag, fix):
    tag = tag.strip().lower()
    fix = " ".join(fix.split())
    if not tag or not fix:
        print("usage: lessons.py add \"<tag>\" \"<one-line verified fix>\"", file=sys.stderr)
        return 2
    repo = Path.cwd().name
    cx = connect()
    dupe = cx.execute("SELECT 1 FROM lessons WHERE tag=? AND fix=? AND repo=?",
                      (tag, fix, repo)).fetchone()
    if dupe:
        cx.close()
        print("[LESSON] already stored under %s" % tag)
        return 0
    cx.execute("INSERT INTO lessons(tag, fix, repo) VALUES(?,?,?)", (tag, fix, repo))
    cx.commit()
    total = cx.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
    cx.close()
    print("[LESSON] stored %s from %s, %d lesson(s) on file" % (tag, repo, total))
    return 0


def recall(query):
    query = " ".join(query.split())
    if not query:
        print("usage: lessons.py recall \"<error or keyword>\"", file=sys.stderr)
        return 2
    if not DB.exists():
        print("no lessons yet: add one with 'lessons.py add \"<tag>\" \"<fix>\"'")
        return 0
    cx = connect()
    like = "%" + query.lower() + "%"
    rows = cx.execute("SELECT tag, fix, repo, ts FROM lessons WHERE LOWER(tag) LIKE ? OR "
                      "LOWER(fix) LIKE ? ORDER BY ts DESC LIMIT ?", (like, like, TOP)).fetchall()
    cx.close()
    for tag, fix, repo, ts in rows:
        print("[LESSON] %s | %s (%s, %s)" % (tag, fix, repo, ts.split()[0]))
    if not rows:
        print("no lesson for: %s" % query)
    return 0


def main(argv):
    if len(argv) < 3 or argv[1] not in ("add", "recall"):
        print("usage: lessons.py add \"<tag>\" \"<fix>\" | lessons.py recall \"<keyword>\"",
              file=sys.stderr)
        return 2
    if argv[1] == "add":
        return add(argv[2], " ".join(argv[3:]))
    return recall(" ".join(argv[2:]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
