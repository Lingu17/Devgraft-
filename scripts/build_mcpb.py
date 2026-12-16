#!/usr/bin/env python3
"""Pack the desktop bundle into dist/devgraft.mcpb. Standard library only.

A .mcpb file is a zip with manifest.json at its root. Double-clicking it installs the
connection into a desktop AI app, so the bundle carries the manifest and the policies
a directory listing asks for, and nothing else.
"""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "devgraft.mcpb"
MANIFEST = ROOT / "mcpb" / "manifest.json"
EXTRA = ["PRIVACY.md", "TERMS.md", "LICENSE"]
NEEDED = ["manifest_version", "name", "version", "description", "author", "server"]


def manifest():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    missing = [k for k in NEEDED if k not in data]
    if missing:
        raise SystemExit("mcpb/manifest.json is missing %s" % ", ".join(missing))
    server = data["server"].get("mcp_config") or {}
    if not server.get("url"):
        raise SystemExit("mcpb/manifest.json has no server url")
    return data


def build():
    data = manifest()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(data, indent=2) + "\n")
        for name in EXTRA:
            path = ROOT / name
            if path.is_file():
                zf.write(path, name)
    return data


def main(argv):
    data = build()
    with zipfile.ZipFile(OUT) as zf:
        bad = zf.testzip()
        names = zf.namelist()
    if bad:
        raise SystemExit("bundle is corrupt at %s" % bad)
    if "--check" in argv:
        print("ok")
        return 0
    print("built %s (%d bytes) for %s %s"
          % (OUT.relative_to(ROOT), OUT.stat().st_size, data["name"], data["version"]))
    print("contents: %s" % ", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
