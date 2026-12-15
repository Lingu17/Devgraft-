#!/usr/bin/env python3
"""Guard, signature oracle, then the repo's own suite twice in a row. Pillar 33 in executable form."""
import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RUNNERS = [
    ("tests/verify.py", [sys.executable, "tests/verify.py"]),
    ("pytest.ini", [sys.executable, "-m", "pytest", "-q"]),
    ("pyproject.toml", [sys.executable, "-m", "pytest", "-q"]),
    ("package.json", ["npm", "test", "--silent"]),
    ("go.mod", ["go", "test", "./..."]),
    ("Cargo.toml", ["cargo", "test", "--quiet"]),
]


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


def twice(root, marker, cmd):
    print("test runner: %s -> %s" % (marker, " ".join(cmd)))
    for attempt in (1, 2):
        code, text = run(cmd, root)
        print("[run %d/2] exit %d" % (attempt, code))
        if code != 0:
            print(tail(text, 8))
            return code
    print("2x verification passed: the suite reproduced a clean run twice")
    return 0


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("-")]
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
    return twice(root, marker, cmd)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
