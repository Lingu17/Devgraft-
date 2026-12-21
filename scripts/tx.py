"""Run a command in a throwaway worktree and keep the result only if every gate passes.

An agent that edits in place has already damaged the repository by the time a test fails,
and "undo it" is then another guess. Here the edit happens somewhere else: the main tree
is only ever written to after the gates are green, so a failure costs nothing to abandon.
"""
import audit
import env_scrub
import failure_memory
import os
import signal
import protect
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from devgraft import budget                     # noqa: E402  (ROOT must be on the path first)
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


def blast(wt, limits):
    """Measured after the command, because the size of a change is not knowable before it."""
    names = changed(wt)
    if limits.get("files") is not None and len(names) > limits["files"]:
        return "files", len(names), limits["files"]
    if limits.get("lines") is None:
        return None, 0, 0
    code, patch = git(["diff", "--numstat", "HEAD"], wt)
    total = 0
    for row in (patch or "").splitlines():
        parts = row.split("\t")
        if len(parts) >= 2:
            total += sum(int(n) for n in parts[:2] if n.isdigit())
    for rel in untracked(wt):
        here = Path(wt) / rel
        if here.is_file():
            total += len(here.read_text(encoding="utf-8", errors="replace").splitlines())
    if total > limits["lines"]:
        return "lines", total, limits["lines"]
    return None, 0, 0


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


def strip_pairs(args, flags):
    out, skip = [], False
    for item in args:
        if skip:
            skip = False
            continue
        if item in flags:
            skip = True
            continue
        out.append(item)
    return out


def size_caps(args):
    out = {}
    for flag, key in (("--max-files", "files"), ("--max-lines", "lines")):
        if flag in args:
            spot = args.index(flag)
            if spot + 1 < len(args):
                out[key] = int(args[spot + 1])
    return out


def child_env(passing):
    """Built once per run: the command never sees a credential it has no use for."""
    clean, dropped = env_scrub.scrub_env(pass_env=passing)
    if dropped:
        print("tx: withheld %d credential variable(s) from the command" % len(dropped))
    return clean


def timed(cmd, wt, money, env=None):
    """A deadline that only reports afterwards is not a deadline: the command is killed.

    The whole process group goes, not just the command. A shell one-liner leaves its
    children behind otherwise, and they hold the output pipe open long after the kill,
    so the runaway keeps running and the caller keeps waiting.
    """
    if money.max_seconds is None:
        done = subprocess.run(cmd, cwd=str(wt), env=env)
        money.step()
        return done
    group = os.name == "posix"
    child = subprocess.Popen(cmd, cwd=str(wt), start_new_session=group, env=env)
    try:
        child.wait(timeout=money.max_seconds)
    except subprocess.TimeoutExpired:
        reap(child, group)
        raise budget.Exceeded("seconds", float(money.elapsed()), float(money.max_seconds))
    money.step()
    return subprocess.CompletedProcess(cmd, child.returncode)


def reap(child, group):
    """Signal the group, then the child. A race where it exits first is the wanted end."""
    if group and child.poll() is None:
        try:
            os.killpg(os.getpgid(child.pid), signal.SIGKILL)
        except OSError as err:                 # it exited between the poll and the signal
            print("tx: process group already gone (%s)" % (err.strerror or err))
    child.kill()
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        print("tx: the command did not die within 5s of being killed", file=sys.stderr)


def first_file(wt):
    """One representative path: a lesson about everything is a lesson about nothing."""
    names = changed(wt)
    return names[0] if names else ""


def too_big(root, wt, limits):
    """A change nobody can review is a change nobody did review."""
    kind, actual, cap = blast(wt, limits)
    if not kind:
        return False
    print("BLAST RADIUS EXCEEDED (%s): %d > %d" % (kind, actual, cap))
    print("    FIX: split the change into smaller scoped commits or pass --max-%s <N>" % kind)
    print("tx: main tree untouched.")
    audit.log_event("tx", root, "blast-radius-exceeded", "%s %d > %d" % (kind, actual, cap))
    failure_memory.record_lesson("blast radius (%s)" % kind, first_file(wt),
                                 "split the change into smaller scoped commits")
    return True


def attempt(root, cmd, wt, allow=False, caps=None, limits=None, clean=None):
    code, text = git(["worktree", "add", "--detach", str(wt), "HEAD"], root)
    if code != 0:
        print("tx: could not create a worktree:\n%s" % text.strip(), file=sys.stderr)
        return 1
    money = budget.Budget(**(caps or {}))
    try:
        done = timed(cmd, wt, money, clean)
    except budget.Exceeded as err:
        print(str(err))
        print("tx: main tree untouched.")
        audit.log_event("tx", root, "budget-exceeded", "%s %s > %s"
                        % (err.kind, budget.fmt(err.actual), budget.fmt(err.limit)))
        return 1
    if done.returncode != 0:
        print("tx: the command failed (exit %d). Main tree untouched." % done.returncode)
        audit.log_event("tx", root, "command-failed", "exit %d" % done.returncode)
        return done.returncode
    if too_big(root, wt, limits or {}):
        return 1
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
        failure_memory.record_lesson("%s gate" % name, first_file(wt),
                                     "the %s gate refused this change, read its output first"
                                     % name)
        return 1
    count = harvest(wt, root)
    print("TX COMMITTED: %d files updated, gates green" % count)
    audit.log_event("tx", root, "committed", "%d file(s): %s" % (count, ", ".join(hits) or "none protected"))
    return 0


def main(argv):
    args = argv[1:]
    allow = "--allow-dirty" in args
    guarded = "--allow-protected" in args
    args = env_scrub.strip_pass_env(args)
    clean = child_env(env_scrub.pass_list(argv[1:]))
    limits = size_caps(args)
    args = strip_pairs(args, ("--max-files", "--max-lines"))
    caps = budget.from_args(args)
    if caps.pop("tokens", None) is not None:
        print("tx: --max-tokens applies to the proxy, not to a command run here",
              file=sys.stderr)
    args = budget.strip_args([a for a in args
                              if a not in ("--allow-dirty", "--allow-protected")])
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        print("usage: tx.py [--allow-dirty] [--allow-protected] [--max-steps N] "
          "[--max-seconds S] [--max-files N] [--max-lines N] [--pass-env KEY] "
          "-- <command...>", file=sys.stderr)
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
        code = attempt(root, args, wt, guarded, caps, limits, clean)
    finally:
        teardown(root, wt)
    return stamp(root) if code == 0 else code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
