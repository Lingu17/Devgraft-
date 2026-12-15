#!/usr/bin/env bash
# devgraft installer. Appends only: existing user rules in every agent file are preserved.
set -euo pipefail

PTR='Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.'
BASE="${DEVGRAFT_BASE:-https://raw.githubusercontent.com/Lingu17/Devgraft-/main}"
MODE="remote"
SRC=""
DEST="$PWD"
PAYLOAD="AGENTS.md COMMANDS.md scripts/rag.py devgraft.py mcp/server.py"
TARGETS="GEMINI.md CLAUDE.md .cursorrules .github/copilot-instructions.md .windsurfrules .clinerules .roorules"

usage() {
  printf '%s\n' "usage: install.sh [--local] [--src DIR] [--dest DIR]"
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --local) MODE="local" ;;
    --src) SRC="${2:-}"; MODE="local"; shift ;;
    --dest) DEST="${2:-}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [ "$MODE" = "local" ] && [ -z "$SRC" ]; then
  SRC="$(cd "$(dirname "$0")" && pwd)"
fi

fetch() {
  rel="$1"
  out="$DEST/$rel"
  if [ "$MODE" = "local" ]; then
    if [ ! -f "$SRC/$rel" ]; then
      printf 'missing local source: %s\n' "$SRC/$rel" >&2
      exit 1
    fi
    if [ "$SRC/$rel" != "$out" ]; then
      cp "$SRC/$rel" "$out"
    fi
    return 0
  fi
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$BASE/$rel" -o "$out"
    return 0
  fi
  if command -v wget >/dev/null 2>&1; then
    wget -qO "$out" "$BASE/$rel"
    return 0
  fi
  printf 'remote install needs curl or wget\n' >&2
  exit 1
}

add_exact() {
  f="$1"
  txt="$2"
  d="$(dirname "$f")"
  if [ ! -d "$d" ]; then
    mkdir -p "$d"
  fi
  if [ -f "$f" ] && grep -Fqx "$txt" "$f"; then
    return 0
  fi
  if [ -s "$f" ] && [ -n "$(tail -c 1 "$f")" ]; then
    printf '\n' >> "$f"
  fi
  printf '%s\n' "$txt" >> "$f"
}

write_mdc() {
  f="$DEST/.cursor/rules/devgraft.mdc"
  printf -- '---\ndescription: devgraft Senior Engineer Rules\nalwaysApply: true\n---\n%s\n' "$PTR" > "$f"
}

add_read_item() {
  f="$1"
  it="$2"
  if grep -q '^[[:space:]]*read:[[:space:]]*\[' "$f"; then
    sed -i.bak "s#^\([[:space:]]*read:[[:space:]]*\[\)#\1$it, #" "$f"
    rm -f "$f.bak"
    return 0
  fi
  if grep -q '^[[:space:]]*read:[[:space:]]*[^[:space:]]' "$f"; then
    sed -i.bak "s#^\([[:space:]]*read:[[:space:]]*\)\([^[:space:]].*\)\$#\1[$it, \2]#" "$f"
    rm -f "$f.bak"
    return 0
  fi
  awk -v it="$it" '{print} /^[[:space:]]*read:[[:space:]]*$/ && !d {print "  - " it; d=1}' "$f" > "$f.tmp"
  mv "$f.tmp" "$f"
}

aider_cfg() {
  f="$DEST/.aider.conf.yml"
  if [ ! -f "$f" ]; then
    printf 'read: [AGENTS.md, COMMANDS.md]\n' > "$f"
    return 0
  fi
  if [ -s "$f" ] && [ -n "$(tail -c 1 "$f")" ]; then
    printf '\n' >> "$f"
  fi
  if ! grep -q '^[[:space:]]*read:' "$f"; then
    printf 'read: [AGENTS.md, COMMANDS.md]\n' >> "$f"
    return 0
  fi
  for it in AGENTS.md COMMANDS.md; do
    if ! grep -Fq "$it" "$f"; then
      add_read_item "$f" "$it"
    fi
  done
}

mkdir -p "$DEST" "$DEST/scripts" "$DEST/mcp" "$DEST/.cursor/rules" "$DEST/.github"

for rel in $PAYLOAD; do
  fetch "$rel"
done

write_mdc

for t in $TARGETS; do
  add_exact "$DEST/$t" "$PTR"
done

aider_cfg

if [ -f "$DEST/.gitignore" ]; then
  add_exact "$DEST/.gitignore" '.rag_index.db'
fi

install_bin() {
  bin="${DEVGRAFT_BIN:-$HOME/.local/bin}"
  if [ -z "${HOME:-}" ]; then
    return 0
  fi
  if ! mkdir -p "$bin" 2>/dev/null; then
    return 0
  fi
  printf '#!/usr/bin/env bash\nexec python3 "%s/devgraft.py" "$@"\n' "$DEST" > "$bin/devgraft"
  chmod +x "$bin/devgraft"
  printf 'cli: %s/devgraft\n' "$bin"
}

install_bin

printf '%s\n' "Welcome to devgraft" "Created by Lingraj" \
  "Synced across Gemini, Claude, Cursor, Copilot, Windsurf, Cline, Roo, Codex, and Aider."
