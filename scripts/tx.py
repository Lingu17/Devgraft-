"""Run a command in a throwaway worktree and keep the result only if every gate passes.

An agent that edits in place has already damaged the repository by the time a test fails,
and "undo it" is then another guess. Here the edit happens somewhere else: the main tree
is only ever written to after the gates are green, so a failure costs nothing to abandon.
"""
import audit
import os
import protect
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATES = [("guard", ["guard.py"]), ("oracle", ["diff_oracle.py"]),
         ("verification", ["verify_edit.py"])]


def git(args, cwd):
    done = subprocess.run(["git"] + args, cwd=str(cwd), capture_output=True, text=True)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def inside(root):
    code, _ = git(["rev-parse", "--git-dir"], root)
    return code == 0


def dirty(root):
    code, text = git(["status", "--porcelain"], root)
    return [line for line in text.splitlines() if line.strip()] if code == 0 else []


def gates(wt):
    """Named one at a time, so a failure says which gate stopped it rather than just failing."""
    for name, rest in GATES:
        script = ROOT / "scripts" / rest[0]
        if not script.exists():
            continue
        done = subprocess.run([sys.executable, str(script)] + rest[1:], cwd=str(wt),
                              capture_output=True, text=True)
        if done.returncode != 0:
            return name, ((done.stdout or "") + (done.stderr or "")).strip()
    return None, ""


def untracked(wt):
    code, text = git(["ls-files", "--others", "--exclude-standard", "-z"], wt)
    return [rel for rel in text.split("\0") if rel] if code == 0 else []


def changed(wt):
    """Everything the command touched: edits to tracked files plus any new ones."""
    code, names = git(["diff", "--name-only", "HEAD"], wt)
    tracked = [rel for rel in names.split("\n") if rel.strip()] if code == 0 else []
    return tracked + untracked(wt)


def harvest(wt, root):
    """Tracked edits come back as one patch; new files are copied, since a patch skips them."""
    touched = set()
    code, patch = git(["diff", "--binary", "HEAD"], wt)
    if code == 0 and patch.strip():
        done = subprocess.run(["git", "apply", "-"], cwd=str(root), input=patch,
                              capture_output=True, text=True)
        if done.returncode != 0:
            raise SystemExit("tx: the worktree diff would not apply cleanly:\n%s"
                             % (done.stderr or "").strip())
        _, names = git(["diff", "--name-only", "HEAD"], wt)
        touched.update(n for n in names.split() if n)
    for rel in untracked(wt):
        src, dest = Path(wt) / rel, Path(root) / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(src), str(dest))
        touched.add(rel)
    return len(touched)


def teardown(root, wt):
    """Always: a worktree left behind makes the next run refuse to start."""
    if wt and Path(wt).exists():
        git(["worktree", "remove", "--force", str(wt)], root)
    if wt:
        shutil.rmtree(str(wt), ignore_errors=True)
    git(["worktree", "prune"], root)


def stamp(root):
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_edit.py")],
                          cwd=str(root), capture_output=True, text=True)
    return done.returncode


def attempt(root, cmd, wt, allow=False):
    code, text = git(["worktree", "add", "--detach", str(wt), "HEAD"], root)
    if code != 0:
        print("tx: could not create a worktree:\n%s" % text.strip(), file=sys.stderr)
        return 1
    done = subprocess.run(cmd, cwd=str(wt))
    if done.returncode != 0:
        print("tx: the command failed (exit %d). Main tree untouched." % done.returncode)
        audit.log_event("tx", root, "command-failed", "exit %d" % done.returncode)
        return done.returncode
    hits = protect.offenders(changed(wt))
    if hits and not (allow or protect.allowed()):
        protect.report(hits)
        print("tx: main tree untouched.")
        audit.log_event("tx", root, "blocked-protected", ", ".join(hits))
        return 1
    name, text = gates(wt)
    if name:
        print("tx: BLOCKED by the %s gate. Main tree untouched." % name)
        print(text[-1200:] if text else "(no output)")
        audit.log_event("tx", root, "blocked-gate", name)
        return 1
    count = harvest(wt, root)
    print("TX COMMITTED: %d files updated, gates green" % count)
    audit.log_event("tx", root, "committed", "%d file(s): %s" % (count, ", ".join(hits) or "none protected"))
    return 0


def main(argv):
    args = argv[1:]
    allow = "--allow-dirty" in args
    guarded = "--allow-protected" in args
    args = [a for a in args if a not in ("--allow-dirty", "--allow-protected")]
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        print("usage: tx.py [--allow-dirty] [--allow-protected] -- <command...>",
              file=sys.stderr)
        return 1
    root = Path.cwd().resolve()
    if not inside(root):
        print("tx: not a git repository, there is nothing to roll back to", file=sys.stderr)
        return 1
    pending = dirty(root)
    if pending and not allow:
        print("tx: the working tree has %d uncommitted change(s). Commit, stash, or pass "
              "--allow-dirty." % len(pending), file=sys.stderr)
        return 1
    wt = tempfile.mkdtemp(prefix="devgraft_tx_")
    shutil.rmtree(wt, ignore_errors=True)      # git wants to create the directory itself
    try:
        code = attempt(root, args, wt, guarded)
    finally:
        teardown(root, wt)
    return stamp(root) if code == 0 else code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
