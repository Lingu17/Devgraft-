#!/usr/bin/env bash
# devgraft installer. Appends only: existing user rules in every agent file are preserved.
set -euo pipefail

PTR='Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.'
BASE="${DEVGRAFT_BASE:-https://raw.githubusercontent.com/Lingu17/Devgraft-/main}"
MODE="remote"
QUOTA_PTR='Zero-Quota Local Offload (devgraft Pillar 38): run scripts/context_pack.py, scripts/guard.py, and scripts/verify_edit.py locally before spending model context; delegate repo searches, test runs, and routine edits to a fast subagent; truncate shell logs with tail -n 15; checkpoint SESSION_STATE.md every 5 tool-heavy turns.'
SRC=""
DEST="$PWD"
PAYLOAD="AGENTS.md COMMANDS.md scripts/rag.py scripts/guard.py scripts/verify_edit.py scripts/research.py scripts/context_pack.py scripts/diff_oracle.py scripts/lessons.py scripts/audit.py scripts/receipt.py scripts/protect.py scripts/failure_memory.py scripts/quarantine.py scripts/breaker.py devgraft.py mcp/server.py"
DRY="no"
SCOPE="home"
START="no"
DG_HOME="${DEVGRAFT_HOME:-${HOME:-}/.devgraft}"
REPO="${DEVGRAFT_REPO:-https://github.com/Lingu17/Devgraft-}"
TARBALL="${DEVGRAFT_TARBALL:-https://codeload.github.com/Lingu17/Devgraft-/tar.gz/refs/heads/main}"
TARGETS="GEMINI.md CLAUDE.md .cursorrules .github/copilot-instructions.md .windsurfrules .clinerules .roorules"

usage() {
  printf '%s\n' "usage: install.sh [--home|--project] [--start] [--local] [--dry-run] [--src DIR] [--dest DIR]"
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --local) MODE="local" ;;
    --dry-run) DRY="yes" ;;
    --src) SRC="${2:-}"; MODE="local"; shift ;;
    --dest) DEST="${2:-}"; SCOPE="project"; shift ;;
    --project) SCOPE="project" ;;
    --home) SCOPE="home" ;;
    --start) START="yes" ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [ "$MODE" = "local" ] && [ -z "$SRC" ]; then
  SRC="$(cd "$(dirname "$0")" && pwd)"
fi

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
SRC="$(norm "$SRC")"

tag() {
  printf '%-26s %s\n' "$1" "$2"
}

fetch() {
  rel="$1"
  out="$DEST/$rel"
  if [ "$MODE" = "local" ]; then
    if [ ! -f "$SRC/$rel" ]; then
      printf 'missing local source: %s\n' "$SRC/$rel" >&2
      exit 1
    fi
    if [ -f "$out" ] && cmp -s "$SRC/$rel" "$out"; then
      tag "[SKIP - ALREADY SYNCED]" "$rel"
      return 0
    fi
    tag "[CREATE]" "$rel"
    if [ "$DRY" = "yes" ]; then
      return 0
    fi
    if [ "$SRC/$rel" != "$out" ]; then
      cp "$SRC/$rel" "$out"
    fi
    return 0
  fi
  tag "[CREATE]" "$rel"
  if [ "$DRY" = "yes" ]; then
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
  rel="${f#$DEST/}"
  if [ -f "$f" ] && grep -Fqx "$txt" "$f"; then
    tag "[SKIP - ALREADY SYNCED]" "$rel"
    return 0
  fi
  if [ -f "$f" ]; then
    tag "[APPEND]" "$rel"
  else
    tag "[CREATE]" "$rel"
  fi
  if [ "$DRY" = "yes" ]; then
    return 0
  fi
  d="$(dirname "$f")"
  if [ ! -d "$d" ]; then
    mkdir -p "$d"
  fi
  if [ -s "$f" ] && [ -n "$(tail -c 1 "$f")" ]; then
    printf '\n' >> "$f"
  fi
  printf '%s\n' "$txt" >> "$f"
}

write_mdc() {
  f="$DEST/.cursor/rules/devgraft.mdc"
  body="$(printf -- '---\ndescription: devgraft Senior Engineer Rules\nalwaysApply: true\n---\n%s' "$PTR")"
  if [ -f "$f" ] && [ "$(cat "$f")" = "$body" ]; then
    tag "[SKIP - ALREADY SYNCED]" ".cursor/rules/devgraft.mdc"
    return 0
  fi
  tag "[CREATE]" ".cursor/rules/devgraft.mdc"
  if [ "$DRY" = "yes" ]; then
    return 0
  fi
  printf '%s\n' "$body" > "$f"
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
  if [ -f "$f" ] && grep -Fq "AGENTS.md" "$f" && grep -Fq "COMMANDS.md" "$f"; then
    tag "[SKIP - ALREADY SYNCED]" ".aider.conf.yml"
    return 0
  fi
  if [ -f "$f" ]; then
    tag "[APPEND]" ".aider.conf.yml"
  else
    tag "[CREATE]" ".aider.conf.yml"
  fi
  if [ "$DRY" = "yes" ]; then
    return 0
  fi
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

# Native Python on Windows cannot read an MSYS path, and its path separator is a semicolon.
native() {
  if command -v cygpath >/dev/null 2>&1; then
    cygpath -w "$1"
    return 0
  fi
  printf '%s' "$1"
}

path_sep() {
  case "$(uname -s 2>/dev/null)" in
    MINGW*|MSYS*|CYGWIN*) printf ';' ;;
    *) printf ':' ;;
  esac
}

py_bin() {
  for py in python3 python py; do
    if command -v "$py" >/dev/null 2>&1; then
      printf '%s' "$py"
      return 0
    fi
  done
  return 1
}

home_sync() {
  if [ -d "$DG_HOME/.git" ] && command -v git >/dev/null 2>&1; then
    git -C "$DG_HOME" pull --quiet --ff-only >/dev/null 2>&1 || true
    return 0
  fi
  if [ -n "$SRC" ] && [ -f "$SRC/devgraft.py" ]; then
    mkdir -p "$DG_HOME"
    (cd "$SRC" && tar -cf - --exclude .git .) | (cd "$DG_HOME" && tar -xf -)
    return 0
  fi
  if command -v git >/dev/null 2>&1; then
    rm -rf "$DG_HOME.tmp"
    git clone --quiet --depth 1 "$REPO" "$DG_HOME.tmp" >/dev/null 2>&1 || return 1
    rm -rf "$DG_HOME" && mv "$DG_HOME.tmp" "$DG_HOME"
    return 0
  fi
  tmp="$(mktemp -d)"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$TARBALL" -o "$tmp/src.tar.gz" || return 1
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$tmp/src.tar.gz" "$TARBALL" || return 1
  else
    printf 'devgraft: install needs git, curl, or wget\n' >&2
    return 1
  fi
  mkdir -p "$DG_HOME"
  tar -xzf "$tmp/src.tar.gz" -C "$DG_HOME" --strip-components 1 || return 1
  rm -rf "$tmp"
}

home_bin() {
  mkdir -p "$DG_HOME/bin"
  printf '%s\n' '#!/usr/bin/env bash' \
    "DEVGRAFT_HOME=\"\${DEVGRAFT_HOME:-$DG_HOME}\"" \
    'case "$(uname -s 2>/dev/null)" in' \
    '  MINGW*|MSYS*|CYGWIN*) DG_SEP=";"' \
    '    command -v cygpath >/dev/null 2>&1 && DEVGRAFT_HOME="$(cygpath -w "$DEVGRAFT_HOME")" ;;' \
    '  *) DG_SEP=":" ;;' \
    'esac' \
    'export DEVGRAFT_HOME' \
    'for py in python3 python py; do' \
    '  if command -v "$py" >/dev/null 2>&1; then' \
    '    PYTHONPATH="$DEVGRAFT_HOME${PYTHONPATH:+$DG_SEP$PYTHONPATH}" exec "$py" -m devgraft "$@"' \
    '  fi' \
    'done' \
    "printf 'devgraft: no python interpreter on PATH\\n' >&2" \
    'exit 1' > "$DG_HOME/bin/devgraft"
  chmod +x "$DG_HOME/bin/devgraft"
}

home_path() {
  line="export PATH=\"$DG_HOME/bin:\$PATH\" # devgraft"
  shell_name="$(basename "${SHELL:-sh}")"
  case "$shell_name" in
    zsh) rc="$HOME/.zshrc" ;;
    bash) rc="$HOME/.bashrc" ;;
    fish) rc="$HOME/.config/fish/config.fish"
          line="set -gx PATH $DG_HOME/bin \$PATH # devgraft" ;;
    *) rc="$HOME/.profile" ;;
  esac
  mkdir -p "$(dirname "$rc")" 2>/dev/null || return 0
  if [ -f "$rc" ] && grep -Fq "# devgraft" "$rc"; then
    return 0
  fi
  if [ -s "$rc" ] && [ -n "$(tail -c 1 "$rc")" ]; then
    printf '\n' >> "$rc"
  fi
  printf '%s\n' "$line" >> "$rc"
}

home_install() {
  if [ -z "${HOME:-}" ]; then
    printf 'devgraft: no HOME to install into\n' >&2
    exit 1
  fi
  if [ "$DRY" = "yes" ]; then
    printf '%s\n' "devgraft dry run: no file will be written." ""
    tag "[CREATE]" "$DG_HOME"
    tag "[CREATE]" "$DG_HOME/bin/devgraft"
    tag "[APPEND]" "shell PATH for ${SHELL:-sh}"
    tag "[SKIP - ALREADY SYNCED]" "devgraft wire --all"
    printf '%s\n' "" "Dry run complete. Rerun without --dry-run to apply."
    exit 0
  fi
  if ! home_sync; then
    printf 'devgraft: could not fetch %s\n' "$REPO" >&2
    exit 1
  fi
  home_bin
  home_path
  if py="$(py_bin)"; then
    dg_native="$(native "$DG_HOME")"
    sep="$(path_sep)"
    DEVGRAFT_HOME="$dg_native" \
      PYTHONPATH="$dg_native${PYTHONPATH:+$sep$PYTHONPATH}" \
      "$py" -m devgraft wire --all --quiet >/dev/null 2>&1 || true
  fi
  printf '%s\n' "Welcome to Devgraft" "Created by Lingraj" \
    "Gateway, dashboard, and MCP server ready on http://localhost:20129" \
    "Run devgraft to open the dashboard. Nothing was written to this folder."
  if [ "$START" = "yes" ] && [ -x "$DG_HOME/bin/devgraft" ]; then
    exec "$DG_HOME/bin/devgraft" serve
  fi
  exit 0
}

if [ "$SCOPE" = "home" ]; then
  home_install
fi

if [ "$DRY" = "yes" ]; then
  printf '%s\n' "devgraft dry run: no file will be written." ""
fi

if [ "$DRY" != "yes" ]; then
  mkdir -p "$DEST" "$DEST/scripts" "$DEST/mcp" "$DEST/.cursor/rules" "$DEST/.github"
fi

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

claude_global() {
  f="${DEVGRAFT_CLAUDE_MD:-${HOME:-}/.claude/CLAUDE.md}"
  if [ -z "${HOME:-}" ] && [ -z "${DEVGRAFT_CLAUDE_MD:-}" ]; then
    return 0
  fi
  d="$(dirname "$f")"
  if [ ! -d "$d" ] && [ "$DRY" != "yes" ] && ! mkdir -p "$d" 2>/dev/null; then
    return 0
  fi
  if [ -e "$f" ] && [ ! -w "$f" ]; then
    return 0
  fi
  add_exact "$f" "$QUOTA_PTR"
}

claude_global

install_bin() {
  bin="$(norm "${DEVGRAFT_BIN:-$HOME/.local/bin}")"
  if [ -z "${HOME:-}" ]; then
    return 0
  fi
  if [ "$DRY" = "yes" ]; then
    tag "[CREATE]" "$bin/devgraft"
    return 0
  fi
  if ! mkdir -p "$bin" 2>/dev/null; then
    return 0
  fi
  printf '%s\n' '#!/usr/bin/env bash' \
    'for py in python3 python py; do' \
    '  if command -v "$py" >/dev/null 2>&1; then' \
    "    exec \"\$py\" \"$DEST/devgraft.py\" \"\$@\"" \
    '  fi' \
    'done' \
    "printf 'devgraft: no python interpreter on PATH\\n' >&2" \
    'exit 1' > "$bin/devgraft"
  chmod +x "$bin/devgraft"
  printf 'cli: %s/devgraft\n' "$bin"
}

install_bin

if [ "$DRY" = "yes" ]; then
  printf '%s\n' "" "Dry run complete. Rerun without --dry-run to apply."
  exit 0
fi

printf '%s\n' "Welcome to Devgraft" "Created by Lingraj" \
  "Synced across Gemini, Claude, Cursor, Copilot, Windsurf, Cline, Roo, Codex, and Aider."
