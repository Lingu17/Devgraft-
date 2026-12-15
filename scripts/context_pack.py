#!/usr/bin/env python3
"""Single-shot context pack: top RAG chunks, cross-file callers, and the matching test file."""
import ast, re, sqlite3, sys
from pathlib import Path

DB = ".rag_index.db"
BUDGET = 4800
TOP, REF_CAP = 3, 8
SPLIT = re.compile(r"[^\w.]+")
TESTS = ("tests/test_{s}.py", "tests/{s}_test.py", "tests/test_{s}.js",
         "{d}/{s}.test.ts", "{d}/{s}.test.tsx", "{d}/{s}.test.js")


def hits(cx, terms):
    marks = ",".join("?" * len(terms))
    rows = cx.execute("SELECT p,s,e,sym,b FROM c WHERE sym IN (%s) LIMIT ?" % marks,
                      terms + [TOP]).fetchall()
    if cx.execute("SELECT 1 FROM sqlite_master WHERE name='c' AND sql LIKE '%fts5%'").fetchone():
        rows += cx.execute("SELECT p,s,e,sym,b FROM c WHERE c MATCH ? ORDER BY rank LIMIT ?",
                           (" OR ".join('"%s"' % t for t in terms), TOP)).fetchall()
    else:
        where = " OR ".join(["b LIKE ?"] * len(terms))
        rows += cx.execute("SELECT p,s,e,sym,b FROM c WHERE %s LIMIT ?" % where,
                           ["%%%s%%" % t for t in terms] + [TOP]).fetchall()
    out, seen = [], set()
    for row in rows:
        if row[:3] not in seen:
            seen.add(row[:3])
            out.append(row)
    return out[:TOP]


def callers(cx, syms, own):
    out, seen = [], set()
    for sym in syms:
        for p, line in cx.execute("SELECT path,line FROM xref WHERE sym=? ORDER BY path,line",
                                  (sym,)):
            if any(p == dp and ds <= line <= de for dp, ds, de in own) or (sym, p) in seen:
                continue
            seen.add((sym, p))
            out.append((sym, p, line))
    return out[:REF_CAP]


def test_for(paths):
    """Names only: turn 1 needs the case list, not 400 lines of fixtures."""
    for p in paths:
        src = Path(p)
        for pat in TESTS:
            rel = Path(pat.format(s=src.stem, d=src.parent.as_posix()))
            if not rel.is_file():
                continue
            try:
                tree = ast.parse(rel.read_text(encoding="utf-8", errors="replace"))
            except (OSError, SyntaxError):
                return rel.as_posix(), []
            return rel.as_posix(), [n.name for n in ast.walk(tree)
                                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                                    and n.name.startswith("test")]
    return "", []


def emit(query, rows, refs, rel, cases):
    used = 0
    print("[PACK] %s | budget %d tokens" % (query, BUDGET // 4))
    for p, s, e, sym, body in rows:
        if used >= BUDGET:
            break
        text = body.rstrip("\n")[:BUDGET - used]
        used += len(text)
        print("[CODE] %s:%d-%d %s" % (p, s, e, sym or "chunk"))
        print(text)
    for sym, p, line in refs:
        print("[REF] %s -> %s:%d" % (sym, p, line))
    if rel:
        print("[TEST] %s" % rel)
    if cases:
        print("[TEST-FN] %s" % ", ".join(cases[:12]))
    print("[PACK] %d chunks, %d refs, %d test, about %d tokens"
          % (len(rows), len(refs), 1 if rel else 0, used // 4))


def pack(query):
    if not Path(DB).exists():
        print("no index: run 'python3 scripts/rag.py index' first", file=sys.stderr)
        return 1
    terms = [t for t in SPLIT.split(query) if t]
    if not terms:
        print("empty query", file=sys.stderr)
        return 2
    cx = sqlite3.connect(DB)
    rows = hits(cx, terms)
    own = [(p, s, e) for p, s, e, _, _ in rows]
    refs = callers(cx, [r[3] for r in rows if r[3]] or terms, own)
    cx.close()
    rel, cases = test_for([r[0] for r in rows])
    emit(query, rows, refs, rel, cases)
    return 0


def main(argv):
    if len(argv) < 2:
        print("usage: context_pack.py \"<task or symbol>\"", file=sys.stderr)
        return 2
    return pack(" ".join(argv[1:]).strip())


if __name__ == "__main__":
    sys.exit(main(sys.argv))
