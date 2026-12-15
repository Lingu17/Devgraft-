#!/usr/bin/env python3
"""Local codebase RAG: AST chunking, incremental hashing, and a cross-file call-graph tracer."""
import ast, hashlib, os, re, sqlite3, sys

EXT = {".py", ".js", ".ts", ".tsx", ".go", ".rs", ".java", ".c", ".cpp", ".md"}
BRACE = {".js", ".ts", ".tsx", ".go", ".rs", ".java", ".c", ".cpp"}
SKIP = {".git", "node_modules", "dist", ".next", "venv", "__pycache__"}
DB, SIZE, STEP, TOP = ".rag_index.db", 35, 25, 3
HEAD = re.compile(r"^[\t ]*(?:export\s+|public\s+|private\s+|protected\s+|static\s+|async\s+)*"
                  r"(?:function|class|func|fn|type|interface|struct|impl)\s+([A-Za-z_]\w*)")
WORD = re.compile(r"[A-Za-z_]\w{2,}")


def files(root):
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for n in names:
            if os.path.splitext(n)[1] in EXT:
                yield os.path.join(base, n)


def relname(path, root):
    """Windows relpath yields app\\api.py, which no caller and no test can match."""
    return os.path.relpath(path, root).replace(os.sep, "/")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def py_chunks(text, lines):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    head = [l for l in lines[:40] if l.startswith(("import ", "from "))]
    out = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        s = node.lineno
        e = getattr(node, "end_lineno", s) or s
        body = "".join(head) + "".join(lines[s - 1:e])
        out.append((s, e, body, node.name))
    return out or None


def brace_chunks(lines):
    out, i, n = [], 0, len(lines)
    while i < n:
        m = HEAD.match(lines[i])
        if not m:
            i += 1
            continue
        depth, j = 0, i
        while j < n:
            depth += lines[j].count("{") - lines[j].count("}")
            j += 1
            if depth <= 0 and j > i and "{" in "".join(lines[i:j]):
                break
        out.append((i + 1, min(j, n), "".join(lines[i:j]), m.group(1)))
        i = j
    return out or None


def window(lines):
    out = []
    for i in range(0, len(lines), STEP):
        end = min(i + SIZE, len(lines))
        out.append((i + 1, end, "".join(lines[i:end]), ""))
        if end >= len(lines):
            break
    return out


def chunks(path, text):
    lines = text.splitlines(True)
    ext = os.path.splitext(path)[1]
    found = py_chunks(text, lines) if ext == ".py" else (brace_chunks(lines) if ext in BRACE else None)
    return found or window(lines)


def schema(cx):
    try:
        cx.execute("CREATE VIRTUAL TABLE IF NOT EXISTS c USING "
                   "fts5(p UNINDEXED, s UNINDEXED, e UNINDEXED, sym, b)")
    except sqlite3.OperationalError:
        cx.execute("CREATE TABLE IF NOT EXISTS c(p TEXT, s INT, e INT, sym TEXT, b TEXT)")
    cx.execute("CREATE TABLE IF NOT EXISTS file_meta(path TEXT PRIMARY KEY, mtime REAL, sha TEXT)")
    cx.execute("CREATE TABLE IF NOT EXISTS xref(sym TEXT, path TEXT, line INT)")
    cx.execute("CREATE INDEX IF NOT EXISTS xref_sym ON xref(sym)")


def open_db():
    fresh = not os.path.exists(DB)
    cx = sqlite3.connect(DB)
    if not fresh:
        have = {r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type IN "
                                         "('table','view')")}
        if not {"c", "file_meta", "xref"} <= have:
            cx.close()
            os.remove(DB)
            cx = sqlite3.connect(DB)
    schema(cx)
    return cx


def stale(cx, path):
    row = cx.execute("SELECT mtime, sha FROM file_meta WHERE path=?", (path,)).fetchone()
    if not row:
        return True
    return abs(row[0] - os.path.getmtime(path)) > 1e-6 or row[1] != digest(path)


def put(cx, rel, path, text):
    cx.execute("DELETE FROM c WHERE p=?", (rel,))
    n = 0
    for s, e, body, sym in chunks(path, text):
        cx.execute("INSERT INTO c VALUES(?,?,?,?,?)", (rel, s, e, sym, body))
        n += 1
    cx.execute("REPLACE INTO file_meta VALUES(?,?,?)", (path, os.path.getmtime(path), digest(path)))
    return n


def prune(cx, seen):
    gone = [r[0] for r in cx.execute("SELECT path FROM file_meta") if r[0] not in seen]
    for path in gone:
        cx.execute("DELETE FROM file_meta WHERE path=?", (path,))
    return gone


def trace(cx, root):
    defs = {r[0] for r in cx.execute("SELECT DISTINCT sym FROM c WHERE sym != ''")}
    cx.execute("DELETE FROM xref")
    if not defs:
        return 0
    n = 0
    for path in files(root):
        rel = relname(path, root)
        for i, line in enumerate(read(path).splitlines(), 1):
            for word in set(WORD.findall(line)):
                if word in defs:
                    cx.execute("INSERT INTO xref VALUES(?,?,?)", (word, rel, i))
                    n += 1
    return n


def index(root):
    cx = open_db()
    seen, fresh, kept = set(), 0, 0
    for path in files(root):
        seen.add(path)
        rel = relname(path, root)
        if not stale(cx, path):
            kept += 1
            continue
        fresh += put(cx, rel, path, read(path))
    gone = prune(cx, seen)
    for path in gone:
        cx.execute("DELETE FROM c WHERE p=?", (relname(path, root),))
    refs = trace(cx, root) if (fresh or gone) else -1
    cx.commit()
    cx.close()
    print("indexed %d chunks, skipped %d unchanged, pruned %d, traced %d refs"
          % (fresh, kept, len(gone), refs))


def rows_for(cx, terms, fts):
    if fts:
        expr = " OR ".join('"%s"' % t for t in terms)
        hits = cx.execute("SELECT p,s,e,b FROM c WHERE sym IN (%s) LIMIT ?"
                          % ",".join("?" * len(terms)), list(terms) + [TOP]).fetchall()
        more = cx.execute("SELECT p,s,e,b FROM c WHERE c MATCH ? ORDER BY rank LIMIT ?",
                          (expr, TOP)).fetchall()
    else:
        where = " OR ".join(["b LIKE ?"] * len(terms))
        hits = cx.execute("SELECT p,s,e,b FROM c WHERE sym IN (%s) LIMIT ?"
                          % ",".join("?" * len(terms)), list(terms) + [TOP]).fetchall()
        more = cx.execute("SELECT p,s,e,b FROM c WHERE %s LIMIT ?" % where,
                          ["%%%s%%" % t for t in terms] + [TOP]).fetchall()
    out = []
    for row in hits + more:
        if row not in out:
            out.append(row)
    return out[:TOP]


def need_db():
    if os.path.exists(DB):
        return False
    print("no index: run 'python3 scripts/rag.py index' first", file=sys.stderr)
    return True


def search(q):
    if need_db():
        return 1
    terms = [t for t in re.split(r"[^\w.]+", q) if t]
    if not terms:
        print("empty query", file=sys.stderr)
        return 2
    cx = sqlite3.connect(DB)
    fts = bool(cx.execute("SELECT 1 FROM sqlite_master WHERE name='c' AND sql LIKE '%fts5%'").fetchone())
    rows = rows_for(cx, terms, fts)
    cx.close()
    for p, s, e, b in rows:
        print("%s:%d-%d" % (p, s, e))
        print(b.rstrip("\n"))
    if not rows:
        print("no match for: %s" % q)
    return 0


def refs(sym):
    if need_db():
        return 1
    cx = sqlite3.connect(DB)
    spots = cx.execute("SELECT p,s,e FROM c WHERE sym=? ORDER BY p", (sym,)).fetchall()
    for p, s, e in spots:
        print("[DEF] %s:%d-%d" % (p, s, e))
    own = {(p, s, e) for p, s, e in spots}
    seen = set()
    for p, line in cx.execute("SELECT path,line FROM xref WHERE sym=? ORDER BY path,line", (sym,)):
        if any(p == dp and ds <= line <= de for dp, ds, de in own):
            continue
        if (p, line) in seen:
            continue
        seen.add((p, line))
        print("[REF] %s:%d" % (p, line))
    cx.close()
    if not spots and not seen:
        print("no definition or reference for: %s" % sym)
    return 0


def main(argv):
    cmds = ("index", "search", "refs")
    if len(argv) < 2 or argv[1] not in cmds:
        print("usage: rag.py index [root] | rag.py search \"<query>\" | rag.py refs \"<symbol>\"",
              file=sys.stderr)
        return 2
    if argv[1] == "index":
        index(argv[2] if len(argv) > 2 else ".")
        return 0
    if argv[1] == "refs":
        return refs(" ".join(argv[2:]).strip())
    return search(" ".join(argv[2:]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
