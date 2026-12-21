"""Hand a child process the environment it needs, and nothing it could leak.

A command run on an agent's behalf inherits every secret the shell is carrying. Most of
them it has no use for, and one careless `env` in a build script puts them in a log. The
rule here is deny-by-pattern over an explicit keep list, and matching is case-insensitive
because Windows environment names are, so a lowercase copy of a key is still that key.
"""
import os
import re

# Two rules. A name that ends in a credential word, and the few namespaces where a
# credential is the usual inhabitant. Wider than this starts removing proxy and CA
# settings that builds need, which breaks the command this is meant to protect; narrower
# misses the lowercase copies. --pass-env is the escape hatch for the rest.
DENY = re.compile(
    r"(.*(_|^)(KEY|KEYS|TOKEN|TOKENS|SECRET|SECRETS|PASSWORD|PASSWD|CREDENTIAL|CREDENTIALS)$)"
    r"|(^(AWS|GITHUB|OPENAI|ANTHROPIC|GROQ)_.*)"
    r"|(^GOOGLE_API_.*)|(.*API_KEY.*)|(.*ACCESS_KEY.*)|(.*PRIVATE_KEY.*)",
    re.I)
# Names inside a denied namespace that configure a client rather than authenticate it.
ALLOW = re.compile(r"^(AWS_(CA_BUNDLE|REGION|DEFAULT_REGION|PROFILE|CONFIG_FILE)"
                   r"|(ANTHROPIC|OPENAI|GROQ|GITHUB)_BASE_URL"
                   r"|GITHUB_(REPOSITORY|ACTOR|WORKFLOW|RUN_ID|SHA|REF|EVENT_NAME))$", re.I)
KEEP = {"PATH", "HOME", "USERPROFILE", "USERNAME", "USER", "LOGNAME", "SHELL", "TMPDIR",
        "TEMP", "TMP", "LANG", "PWD", "SYSTEMROOT", "COMSPEC", "PATHEXT", "WINDIR",
        "SYSTEMDRIVE", "HOMEDRIVE", "HOMEPATH", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
        "OS", "TERM", "TZ", "LOCALAPPDATA", "APPDATA", "PROGRAMFILES", "PROGRAMDATA"}
KEEP_PREFIX = ("PYTHON", "DEVGRAFT_", "LC_", "VIRTUAL_ENV", "CONDA_", "GIT_")


def keeper(name):
    upper = name.upper()
    return upper in KEEP or upper.startswith(KEEP_PREFIX) or bool(ALLOW.match(name))


def scrub_env(env=None, pass_env=()):
    """Returns a new mapping and the names dropped. Values are never part of either."""
    source = dict(os.environ if env is None else env)
    allowed = {str(n).upper() for n in (pass_env or []) if str(n).strip()}
    out, dropped = {}, []
    for name, value in source.items():
        if name.upper() in allowed or keeper(name):
            out[name] = value
            continue
        if DENY.search(name):
            dropped.append(name)             # the name only: a value here would be the leak
            continue
        out[name] = value
    return out, sorted(dropped)


def pass_list(args):
    """Repeatable --pass-env, read without disturbing the rest of the command line."""
    out = []
    for idx, item in enumerate(args):
        if item == "--pass-env" and idx + 1 < len(args):
            out.append(args[idx + 1])
    return out


def strip_pass_env(args):
    out, skip = [], False
    for item in args:
        if skip:
            skip = False
            continue
        if item == "--pass-env":
            skip = True
            continue
        out.append(item)
    return out
