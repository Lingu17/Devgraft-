#!/usr/bin/env python3
"""Zero-dependency local codebase RAG over SQLite FTS5 with a LIKE fallback."""
import os, re, sqlite3, sys

EXT = {".py", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".c", ".cpp", ".md"}
SKIP = {".git", "node_modules", "dist", ".next", "venv", "__pycache__"}
DB, SIZE, STEP, TOP = ".rag_index.db", 35, 25, 3

def files(root):
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for n in names:
            if os.path.splitext(n)[1] in EXT:
                yield os.path.join(base, n)

def blocks(lines):
    for i in range(0, len(lines), STEP):
        end = min(i + SIZE, len(lines))
        yield i + 1, end, "".join(lines[i:end])
        if end >= len(lines):
            return

def make(cx):
    try:
        cx.execute("CREATE VIRTUAL TABLE c USING fts5(p UNINDEXED, s UNINDEXED, e UNINDEXED, b)")
    except sqlite3.OperationalError:
        cx.execute("CREATE TABLE c(p TEXT, s INT, e INT, b TEXT)")

def index(root):
    if os.path.exists(DB):
        os.remove(DB)
    cx = sqlite3.connect(DB)
    make(cx)
    n = 0
    for f in files(root):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError as err:
            print("skip %s: %s" % (f, err), file=sys.stderr)
            continue
        rel = os.path.relpath(f, root)
        for s, e, body in blocks(lines):
            cx.execute("INSERT INTO c VALUES(?,?,?,?)", (rel, s, e, body))
            n += 1
    cx.commit()
    cx.close()
    print("indexed %d chunks into %s" % (n, DB))

def search(q):
    if not os.path.exists(DB):
        print("no index: run 'python3 scripts/rag.py index' first", file=sys.stderr)
        return 1
    terms = [t for t in re.split(r"[^\w.]+", q) if t]
    if not terms:
        print("empty query", file=sys.stderr)
        return 2
    cx = sqlite3.connect(DB)
    fts = bool(cx.execute("SELECT 1 FROM sqlite_master WHERE name='c' AND sql LIKE '%fts5%'").fetchone())
    if fts:
        expr = " OR ".join('"%s"' % t for t in terms)
        rows = cx.execute("SELECT p,s,e,b FROM c WHERE c MATCH ? ORDER BY rank LIMIT ?", (expr, TOP)).fetchall()
    else:
        where = " OR ".join(["b LIKE ?"] * len(terms))
        args = ["%%%s%%" % t for t in terms] + [TOP]
        rows = cx.execute("SELECT p,s,e,b FROM c WHERE %s LIMIT ?" % where, args).fetchall()
    cx.close()
    for p, s, e, b in rows:
        print("%s:%d-%d" % (p, s, e))
        print(b.rstrip("\n"))
    if not rows:
        print("no match for: %s" % q)
    return 0

def main(argv):
    if len(argv) < 2 or argv[1] not in ("index", "search"):
        print("usage: rag.py index [root] | rag.py search \"<query>\"", file=sys.stderr)
        return 2
    if argv[1] == "index":
        index(argv[2] if len(argv) > 2 else ".")
        return 0
    return search(" ".join(argv[2:]))

if __name__ == "__main__":
    sys.exit(main(sys.argv))
