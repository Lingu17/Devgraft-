"""Caps that stop a run rather than letting it drift until someone notices.

An agent with no ceiling fails by spending: more steps, more minutes, more tokens, with
nothing in the loop to say enough. Every cap here is optional and off by default, because
a limit nobody asked for is its own kind of surprise, and a run that stops for no stated
reason is worse than one that costs too much.
"""
import time


class Exceeded(Exception):
    """Carries the finished sentence, so a caller prints it and stops without a traceback."""

    def __init__(self, kind, actual, limit):
        self.kind, self.actual, self.limit = kind, actual, limit
        Exception.__init__(self, "BUDGET EXCEEDED (%s): %s > %s"
                           % (kind, fmt(actual), fmt(limit)))


def fmt(value):
    return "%.3fs" % value if isinstance(value, float) else str(value)


class Budget(object):
    """None means no limit. Nothing is enforced until a cap is given a number."""

    def __init__(self, steps=None, seconds=None, tokens=None, now=None):
        self.max_steps = steps
        self.max_seconds = seconds
        self.max_tokens = tokens
        self.clock = now or time.time
        self.started = self.clock()
        self.steps = 0
        self.tokens = 0

    def active(self):
        return any(cap is not None for cap in
                   (self.max_steps, self.max_seconds, self.max_tokens))

    def elapsed(self):
        return self.clock() - self.started

    def step(self, tokens=0):
        """Counted first, then checked, so the value reported is the one that tripped it."""
        self.steps += 1
        self.tokens += max(0, int(tokens or 0))
        self.check()

    def check(self):
        if self.max_steps is not None and self.steps > self.max_steps:
            raise Exceeded("steps", self.steps, self.max_steps)
        if self.max_tokens is not None and self.tokens > self.max_tokens:
            raise Exceeded("tokens", self.tokens, self.max_tokens)
        self.deadline()

    def deadline(self):
        if self.max_seconds is None:
            return
        spent = float(self.elapsed())
        if spent > self.max_seconds:
            raise Exceeded("seconds", spent, float(self.max_seconds))


def from_args(args):
    """Reads the three flags out of an argument list without disturbing the rest."""
    found = {}
    for name, key, cast in (("--max-steps", "steps", int), ("--max-seconds", "seconds", float),
                            ("--max-tokens", "tokens", int)):
        if name in args:
            spot = args.index(name)
            if spot + 1 < len(args):
                try:
                    found[key] = cast(args[spot + 1])
                except ValueError:
                    raise SystemExit("%s needs a number, got %r" % (name, args[spot + 1]))
    return found


def strip_args(args):
    out, skip = [], False
    for item in args:
        if skip:
            skip = False
            continue
        if item in ("--max-steps", "--max-seconds", "--max-tokens"):
            skip = True
            continue
        out.append(item)
    return out
