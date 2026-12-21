"""Run a command and shorten the kinds of output that are mostly repetition.

A failing suite says the same thing hundreds of times. The few lines that identify the
failure are what a reader needs, and the rest costs attention, or context, for nothing.
Anything this script does not recognise is passed through byte for byte, because guessing
at an unfamiliar format and dropping the one line that mattered is the worse mistake.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import env_scrub                                # noqa: E402  (path must be set first)

LINE_LIMIT = 80
CHAR_LIMIT = 4000
PYTEST_KEEP = re.compile(r"^(FAILED|ERROR|E\s|=+\s|_+\s|\s*assert\b)")
UNITTEST_KEEP = re.compile(r"^(FAIL:|ERROR:|Ran \d+ test|OK\b|FAILED\b|\s+File \"|\s*\w*Error)")
DIFF_KEEP = re.compile(r"^(diff --git |--- |\+\+\+ |@@ |new file |deleted file |rename )")


def noisy(text):
    return len(text) > CHAR_LIMIT or text.count("\n") > LINE_LIMIT


def kind(cmd):
    """Recognised by the words actually on the command line, not by guessing at content."""
    joined = " ".join(cmd).lower()
    if "pytest" in joined:
        return "pytest"
    if "unittest" in joined:
        return "unittest"
    if re.search(r"\bgit\b.*\bstatus\b", joined):
        return "git-status"
    if re.search(r"\bgit\b.*\b(diff|show)\b", joined):
        return "git-diff"
    return ""


def keep_matching(text, pattern, cap=60):
    rows = [row for row in text.splitlines() if pattern.search(row)]
    if len(rows) > cap:
        rows = rows[:cap] + ["... %d more matching line(s)" % (len(rows) - cap)]
    return rows


def trim_status(text):
    """Branch context, then how many files sit in each section rather than every name."""
    rows, counts, section = [], {}, ""
    for row in text.splitlines():
        if row.startswith(("On branch", "Your branch", "HEAD detached")):
            rows.append(row)
        elif row.endswith(":") and not row.startswith((" ", "\t")):
            section = row.rstrip(":")
            counts.setdefault(section, 0)
        elif row.strip() and (row.startswith(("\t", "  "))) and section:
            counts[section] += 1
    for name, total in counts.items():
        rows.append("%s: %d file(s)" % (name, total))
    return rows


def shorten(text, flavour):
    """Returns None when there is nothing safe to cut, which means print it all."""
    if flavour == "pytest":
        rows = keep_matching(text, PYTEST_KEEP)
    elif flavour == "unittest":
        rows = keep_matching(text, UNITTEST_KEEP)
    elif flavour == "git-diff":
        rows = keep_matching(text, DIFF_KEEP)
    elif flavour == "git-status":
        rows = trim_status(text)
    else:
        return None
    if not rows:
        return None
    return "\n".join(rows) + "\n"


def trim(text, cmd):
    """Short output and unrecognised commands come back untouched: no data is lost."""
    flavour = kind(cmd)
    if not flavour or not noisy(text):
        return text
    short = shorten(text, flavour)
    if short is None or len(short) >= len(text):
        return text
    return short + "[trimmed: %d -> %d chars]\n" % (len(text), len(short))


def main(argv):
    args = argv[1:]
    passing = env_scrub.pass_list(args)
    args = env_scrub.strip_pass_env(args)
    if args and args[0] == "--":
        args = args[1:]
    if not args:
        print("usage: trim_cmd.py [--pass-env KEY] -- <command...>", file=sys.stderr)
        return 1
    clean, dropped = env_scrub.scrub_env(pass_env=passing)
    if dropped:
        sys.stderr.write("trim: withheld %d credential variable(s) from the command\n"
                         % len(dropped))
    try:
        done = subprocess.run(args, capture_output=True, text=True, env=clean)
    except OSError as err:
        print("trim: could not run %s (%s)" % (args[0], err.strerror or err), file=sys.stderr)
        return 127
    sys.stdout.write(trim(done.stdout or "", args))
    # unittest reports on stderr, so trimming stdout alone would never fire for it. Only a
    # recognised command is touched here; everything else keeps its stderr byte for byte.
    sys.stderr.write(trim(done.stderr or "", args))
    return done.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv))
