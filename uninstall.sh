#!/usr/bin/env bash
# devgraft uninstaller. Removes only what devgraft installed; user-written rules are kept.
set -euo pipefail

PTR='Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.'
DEST="$PWD"
PURGE="no"
MANAGED="AGENTS.md COMMANDS.md scripts/rag.py scripts/guard.py scripts/verify_edit.py scripts/research.py scripts/context_pack.py scripts/diff_oracle.py scripts/lessons.py devgraft.py mcp/server.py .cursor/rules/devgraft.mdc"
TARGETS="GEMINI.md CLAUDE.md .cursorrules .github/copilot-instructions.md .windsurfrules .clinerules .roorules"

usage() {
  printf '%s\n' "usage: uninstall.sh [--local] [--dest DIR] [--purge-config]"
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --local) shift; continue ;;
    --dest) DEST="${2:-}"; shift ;;
    --purge-config) PURGE="yes" ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

# Git Bash hands through Windows paths verbatim, and a backslash is an escape to the shell.
# MSYS resolves /c/Users/... in every context, including redirections, so drive letters move there.
norm() {
  p="$(printf '%s' "$1" | tr '\\' '/')"
  case "$p" in
    [A-Za-z]:/*) p="/$(printf '%s' "${p%%:*}" | tr 'A-Z' 'a-z')${p#*:}" ;;
  esac
  printf '%s' "$p"
}

DEST="$(norm "$DEST")"

drop_line() {
  f="$1"
  txt="$2"
  if [ ! -f "$f" ]; then
    return 0
  fi
  tmp="$f.devgraft.tmp"
  grep -Fxv "$txt" "$f" > "$tmp" || true
  mv "$tmp" "$f"
  if [ ! -s "$f" ]; then
    rm -f "$f"
  fi
}

clean_aider() {
  f="$DEST/.aider.conf.yml"
  if [ ! -f "$f" ]; then
    return 0
  fi
  tmp="$f.devgraft.tmp"
  sed -e 's/AGENTS\.md, //g' -e 's/COMMANDS\.md, //g' \
      -e 's/\[AGENTS\.md\]/[]/g' -e 's/\[COMMANDS\.md\]/[]/g' \
      -e 's/, AGENTS\.md\]/]/g' -e 's/, COMMANDS\.md\]/]/g' "$f" \
    | grep -Fxv '  - AGENTS.md' \
    | grep -Fxv '  - COMMANDS.md' > "$tmp" || true
  grep -v '^[[:space:]]*read:[[:space:]]*\[[[:space:]]*\][[:space:]]*$' "$tmp" > "$f" || true
  rm -f "$tmp"
  if [ ! -s "$f" ]; then
    rm -f "$f"
  fi
}

for rel in $MANAGED; do
  rm -f "$DEST/$rel"
done

for t in $TARGETS; do
  drop_line "$DEST/$t" "$PTR"
done

clean_aider

if [ -f "$DEST/.gitignore" ]; then
  drop_line "$DEST/.gitignore" '.rag_index.db'
fi

rm -f "$DEST/.rag_index.db"
rmdir "$DEST/.cursor/rules" "$DEST/.cursor" "$DEST/mcp" "$DEST/scripts" "$DEST/.github" 2>/dev/null || true

if [ "$PURGE" = "yes" ]; then
  rm -rf "${HOME:-/nonexistent}/.devgraft"
  rm -f "${DEVGRAFT_BIN:-${HOME:-/nonexistent}/.local/bin}/devgraft"
  printf '%s\n' "Removed the saved provider config and the devgraft CLI wrapper."
fi

printf '%s\n' "devgraft removed from $DEST" \
  "Your own rules in the agent files were kept. Created by Lingraj."
