#!/usr/bin/env python3
"""Guard, signature oracle, then the repo's own suite twice in a row. Pillar 33 in executable form."""
import audit
import hashlib, json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("DEVGRAFT_HOME") or (Path.home() / ".devgraft"))
LEDGER = HOME / "verified.json"

RUNNERS = [
    ("tests/verify.py", [sys.executable, "tests/verify.py"]),
    ("pytest.ini", [sys.executable, "-m", "pytest", "-q"]),
    ("pyproject.toml", [sys.executable, "-m", "pytest", "-q"]),
    ("package.json", ["npm", "test", "--silent"]),
    ("go.mod", ["go", "test", "./..."]),
    ("Cargo.toml", ["cargo", "test", "--quiet"]),
]


def digest(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None


SOURCE = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".rb", ".sh", ".ps1",
          ".toml", ".cfg", ".ini", ".json", ".yml", ".yaml", ".sql"}


def listing(root, *args):
    """Null-delimited, so a path with a space in it survives the split."""
    out = run(["git"] + list(args) + ["-z"], root)[1]
    return [rel for rel in out.split("\0") if rel]


def tested_files(root, paths):
    """A suite can import anything in the tree, so the pass is a claim about all of it.

    Binding only to the files that happened to be dirty misses the case this exists for: a
    clean tree, a pass, then an edit to a file nobody had touched. Untracked files count too,
    because a new module the suite imports is not yet tracked.
    """
    names = {}
    candidates = listing(root, "ls-files") + listing(root, "ls-files", "--others",
                                                     "--exclude-standard")
    for rel in candidates:
        if Path(rel).suffix.lower() not in SOURCE:
            continue
        here = root / rel
        if here.is_file():                      # a tracked file can be listed after deletion
            names[rel] = digest(here)
    for rel in paths:
        here = root / rel
        if here.is_file():
            names[str(Path(rel))] = digest(here)
    for marker, _ in RUNNERS:
        if (root / marker).is_file():
            names[marker] = digest(root / marker)
    return names


def read_book():
    if not LEDGER.exists():
        return {}
    try:
        return json.loads(LEDGER.read_text())
    except (ValueError, OSError):
        return {}


def record(root, marker, files):
    """None means no stamp was written, so the caller must not report one.

    A pass that cannot be recorded is still a pass, but nothing may cite it later, and
    saying so quietly would be worse than the traceback this replaces.
    """
    entry = {"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "runner": marker, "files": files}
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        # A repo that no longer exists cannot go stale, and its entry grows the file forever.
        book = {k: v for k, v in read_book().items() if Path(k).is_dir()}
        book[str(root)] = entry
        LEDGER.write_text(json.dumps(book, indent=2, sort_keys=True) + "\n")
    except OSError as err:
        print("verify: the suite passed twice, but no stamp could be written to %s (%s)"
              % (LEDGER, err.strerror or err), file=sys.stderr)
        audit.log_event("verify", root, "record-failed", str(LEDGER))
        return None
    audit.log_event("verify", root, "passed", "%d file(s) bound via %s" % (len(files), marker))
    return entry


def drift(was, now):
    """Three ways a stamp stops describing a tree: edited, deleted, or newly arrived.

    The third is the quiet one. A file added after the pass is in no stamp at all,
    so comparing only the stamped names would never notice it.
    """
    return (sorted(rel for rel in was if rel in now and now[rel] != was[rel]),
            sorted(rel for rel in was if rel not in now),
            sorted(rel for rel in now if rel not in was))


def phrase(label, names, cap=8):
    if not names:
        return ""
    extra = "" if len(names) <= cap else " +%d more" % (len(names) - cap)
    return "%s %s%s" % (label, ", ".join(names[:cap]), extra)


def summary(changed, removed, added):
    parts = [phrase("changed", changed), phrase("added", added), phrase("deleted", removed)]
    return "; ".join(part for part in parts if part)


def status(root, quiet=False):
    """A pass is a claim about bytes. Once they change, it is history, not proof."""
    entry = recorded(root)
    if entry is None:
        # A repo with no suite has no pass to go stale, so a hook must not wedge it shut.
        if quiet and pick_runner(root)[1] is None:
            return 0
        print("STALE: no recorded pass for %s" % root)
        return 1
    changed, removed, added = drift(entry["files"], tested_files(root, []))
    if changed or removed or added:
        note_stale(root, changed, removed, added, entry)
        if quiet:
            print("STALE: %s (pass taken %s)" % (summary(changed, removed, added),
                                                 entry["utc"]))
            return 1
        print("STALE: the recorded pass no longer describes this tree.")
        for label, names in (("changed", changed), ("deleted", removed), ("added", added)):
            for rel in names:
                print("  %s since the pass: %s" % (label, rel))
        print("It was taken at %s. Re-run the suite before citing it." % entry["utc"])
        return 1
    if quiet:                                  # a hook has nothing to say when it is happy
        return 0
    print("VERIFIED at %s | %d source file(s) unchanged since the pass"
          % (entry["utc"], len(entry["files"])))
    return 0


def note_stale(root, changed, removed, added, entry):
    audit.log_event("verify", root, "stale",
                    "%d changed, %d added, %d deleted since %s"
                    % (len(changed), len(added), len(removed), entry["utc"]))


def recorded(root):
    if not LEDGER.exists():
        return None
    try:
        return json.loads(LEDGER.read_text()).get(str(root))
    except ValueError:
        return None


def pick_runner(root):
    for marker, cmd in RUNNERS:
        if (root / marker).exists():
            if marker == "pyproject.toml" and not (root / "tests").is_dir():
                continue
            return marker, cmd
    if (root / "tests").is_dir() or (root / "test").is_dir():
        return "unittest", [sys.executable, "-m", "unittest", "discover", "-q"]
    return None, None


def run(cmd, root):
    out = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True)
    return out.returncode, (out.stdout + out.stderr).strip()


def tail(text, lines=6):
    rows = [r for r in text.splitlines() if r.strip()]
    return "\n".join(rows[-lines:])


def guard(root, paths):
    cmd = [sys.executable, str(ROOT / "scripts" / "guard.py")] + list(paths)
    code, text = run(cmd, root)
    print(tail(text, 12) or "guard: no output")
    return code


def oracle(root, paths):
    """Static safety is not enough: a renamed argument passes the guard and breaks every caller."""
    script = ROOT / "scripts" / "diff_oracle.py"
    if not script.exists():
        print("oracle: scripts/diff_oracle.py is not installed, skipped")
        return 0
    code, text = run([sys.executable, str(script)] + list(paths), root)
    print(tail(text, 10) or "oracle: no output")
    return code


def twice(root, marker, cmd, paths):
    print("test runner: %s -> %s" % (marker, " ".join(cmd)))
    before = tested_files(root, paths)
    for attempt in (1, 2):
        code, text = run(cmd, root)
        print("[run %d/2] exit %d" % (attempt, code))
        if code != 0:
            print(tail(text, 8))
            return code
    files = tested_files(root, paths)
    # A suite that writes into its own tree has already invalidated the stamp it is
    # about to earn: the bytes at the end are not the bytes that were tested.
    moved = drift(before, files)
    if any(moved):
        print("MUTATED: the suite changed the tree it ran against, so nothing was stamped.")
        print("  %s" % summary(*moved))
        return 1
    entry = record(root, marker, files)
    if entry is None:
        return 1
    print("2x verification passed: the suite reproduced a clean run twice")
    print("verified %s | %d source file(s) stamped | re-check with verify_edit.py --status"
          % (entry["utc"], len(files)))
    return 0


def main(argv):
    flags = argv[1:]
    args = [a for a in flags if not a.startswith("-")]
    quiet = "--quiet" in flags or "--check-only" in flags
    if quiet or "--status" in flags:
        return status(Path(args[0]).resolve() if args else Path.cwd(), quiet)
    root = Path(args[0]).resolve() if args and Path(args[0]).is_dir() else Path.cwd()
    paths = args if args and not Path(args[0]).is_dir() else []
    code = guard(root, paths)
    if code != 0:
        print("verify: blocked by guard findings")
        return code
    code = oracle(root, paths)
    if code != 0:
        print("verify: blocked by a breaking signature change, update the callers first")
        return code
    marker, cmd = pick_runner(root)
    if not cmd:
        print("verify: no test runner found, guard passed")
        return 0
    return twice(root, marker, cmd, paths)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
