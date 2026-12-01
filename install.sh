#!/bin/sh
# cursor-context-kit installer for macOS and Linux.
#
# Asks where to keep your context files (playbooks), installs the search tool into
# ~/.cursor/context-index, and adds the ctx-context skill and rules to ~/.cursor.
# Every file it changes is recorded in a manifest, so uninstall.sh can undo it.
# Re-running this script upgrades in place.
#
#   ./install.sh                              asks each question
#   ./install.sh --yes --context-dir ~/ctx    no questions; defaults for the rest
set -eu

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

  --context-dir DIR   index this context folder now (interactive: Enter skips)
  --skip-index        defer indexing until ctx reindex (queries never build an index)
  --workflow          install the ticket workflow and model guide rules (default with --yes)
  --no-workflow       do not install those rules
  --tracker NAME      jira, github, linear, or none (names the tracker in the ticket rule)
  --auto-attach       also link playbooks into Cursor's rules folder. Only playbooks with a
                      globs line attach to matching files.
  --yes, -y           do not ask. Use the defaults for anything not given.
  --help, -h          show this help
EOF
}

die() { printf 'install: %s\n' "$*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

HOME_DIR=${HOME:?HOME must be set}
unset CDPATH
KIT=$(cd -- "$(dirname -- "$0")" && pwd)
CTX_HOME=${CTX_HOME:-$HOME_DIR/.cursor/context-index}
RULES=$HOME_DIR/.cursor/rules
SKILL_DIR=$HOME_DIR/.cursor/skills/ctx-context
VENV=$CTX_HOME/.venv
LAUNCHER=$CTX_HOME/ctx
CONFIG=$CTX_HOME/config.toml
MANIFEST=$CTX_HOME/manifest.tsv

CONTEXT_DIR=""
SKIP_INDEX=0
WORKFLOW=ask
TRACKER=ask
AUTO_ATTACH=ask
ASSUME_YES=0
UV=""
PYTHON_BIN=""

while [ $# -gt 0 ]; do
  case $1 in
    --context-dir) [ $# -ge 2 ] || die "--context-dir needs a folder"; CONTEXT_DIR=$2; shift 2 ;;
    --skip-index) SKIP_INDEX=1; shift ;;
    --workflow) WORKFLOW=yes; shift ;;
    --no-workflow) WORKFLOW=no; shift ;;
    --tracker) [ $# -ge 2 ] || die "--tracker needs a name"; TRACKER=$2; shift 2 ;;
    --auto-attach) AUTO_ATTACH=yes; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
done

ask() {
  # $1 question, $2 default. Prints the answer. With --yes, prints the default without asking.
  if [ "$ASSUME_YES" -eq 1 ]; then printf '%s\n' "$2"; return 0; fi
  answer=""
  if [ -t 0 ]; then
    printf '%s [%s]: ' "$1" "$2" >&2
    IFS= read -r answer || true
  elif ( : <> /dev/tty ) 2>/dev/null; then
    printf '%s [%s]: ' "$1" "$2" > /dev/tty
    IFS= read -r answer < /dev/tty || true
  else
    die "no terminal to ask on. Run in a terminal, or pass --yes with the options you want."
  fi
  printf '%s\n' "${answer:-$2}"
}

yes_no() {
  # $1 question, $2 default yes|no. Prints yes or no.
  reply=$(ask "$1 (yes/no)" "$2")
  case $reply in
    y|Y|yes|Yes|YES) printf 'yes\n' ;;
    *) printf 'no\n' ;;
  esac
}

expand_home() {
  case $1 in
    "~") printf '%s\n' "$HOME_DIR" ;;
    \~/*) printf '%s/%s\n' "$HOME_DIR" "${1#"~/"}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

usable_python() {
  "$1" -c 'import sqlite3, sys
if sys.version_info[:2] != (3, 12):
    sys.exit(1)
db = sqlite3.connect(":memory:")
db.enable_load_extension(True)
db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")' >/dev/null 2>&1
}

find_python() {
  for candidate in python3.12 /opt/homebrew/opt/python@3.12/bin/python3.12 /usr/local/opt/python@3.12/bin/python3.12 python3; do
    if usable_python "$candidate"; then
      PYTHON_BIN=$candidate
      return 0
    fi
  done
  return 1
}

# Replace a symlinked folder with a real one, recording the link so uninstall can restore it.
# Without this, writing into the folder would change whatever the link points to.
keep_dir_real() {
  if [ -L "$1" ]; then
    printf 'link\t%s\t%s\n' "$1" "$(readlink "$1")" >> "$MANIFEST"
    rm "$1"
  fi
}

backup_existing() {
  if [ -e "$1.cck-backup" ]; then
    die "$1 exists and so does $1.cck-backup. Move one of them aside, then rerun."
  fi
  mv "$1" "$1.cck-backup"
  printf 'backup\t%s\t%s\n' "$1" "$1.cck-backup" >> "$MANIFEST"
}

# Copy a file from disk to a destination, backing up or relinking whatever was there.
place_file() {
  dst=$2
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ]; then
    printf 'link\t%s\t%s\n' "$dst" "$(readlink "$dst")" >> "$MANIFEST"
    rm "$dst"
  elif [ -e "$dst" ]; then
    backup_existing "$dst"
  fi
  cp "$1" "$dst"
  printf 'created\t%s\n' "$dst" >> "$MANIFEST"
}

link_playbook() {
  dst=$RULES/$(basename "$1")
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    say "  kept $dst (already there)"
    return 0
  fi
  ln -s "$1" "$dst"
  printf 'created\t%s\n' "$dst" >> "$MANIFEST"
}

render() {
  # Fill the placeholders in a shipped file with this machine's launcher path and tracker name.
  sed -e "s|__CTX_LAUNCHER__|$LAUNCHER|g" -e "s|__TRACKER__|$TRACKER_LABEL|g" "$1" > "$2"
}

fetch_model() {
  if CTX_HOME=$CTX_HOME "$LAUNCHER" fetch-model; then
    return 0
  fi
  if [ "$(uname -s)" = Darwin ] && [ ! -s "$CTX_HOME/certs.pem" ]; then
    say "The model download failed. On a corporate laptop, TLS inspection usually causes this."
    if [ "$(yes_no "Export the certificates macOS trusts to $CTX_HOME/certs.pem and retry?" yes)" = yes ]; then
      security find-certificate -a -p > "$CTX_HOME/certs.pem" || die "could not export certificates from the keychain"
      chmod 600 "$CTX_HOME/certs.pem"
      SSL_CERT_FILE=$CTX_HOME/certs.pem
      REQUESTS_CA_BUNDLE=$CTX_HOME/certs.pem
      export SSL_CERT_FILE REQUESTS_CA_BUNDLE
      if "$LAUNCHER" fetch-model; then
        return 0
      fi
    fi
  fi
  die "could not download the embedding model. Check network access, then see docs/corporate-laptops.md and rerun ./install.sh"
}

# ---- preflight --------------------------------------------------------------

case $(uname -s) in
  Darwin|Linux) ;;
  *) die "macOS and Linux only. On Windows, install WSL and run this inside it." ;;
esac
[ -f "$KIT/requirements.lock" ] && [ -d "$KIT/src/cursor_context_kit" ] \
  || die "run this from the cursor-context-kit folder"
for path in "$CTX_HOME" "$RULES" "$SKILL_DIR"; do
  case $path in *"'"*|*'"'*) die "paths with quote characters are not supported: $path" ;; esac
done
mkdir -p "$HOME_DIR/.cursor"

# ---- questions --------------------------------------------------------------

if [ -z "$CONTEXT_DIR" ] && [ "$SKIP_INDEX" -eq 0 ]; then
  CONTEXT_DIR=$(ask "Folder of existing context files to index (press Return to skip)" "")
fi
if [ -z "$CONTEXT_DIR" ]; then
  CONTEXT_DIR=$HOME_DIR/cursor-context
  SKIP_INDEX=1
fi
CONTEXT_DIR=$(expand_home "$CONTEXT_DIR")
case $CONTEXT_DIR in
  /*) ;;
  *) die "the context folder must be an absolute path (or start with ~/)" ;;
esac
case $CONTEXT_DIR in *"'"*|*'"'*) die "the context folder path cannot contain quote characters" ;; esac

if [ "$WORKFLOW" = ask ]; then
  WORKFLOW=$(yes_no "Install the ticket workflow and model guide rules?" yes)
fi
if [ "$WORKFLOW" = yes ] && [ "$TRACKER" = ask ]; then
  TRACKER=$(ask "Issue tracker: jira, github, linear, or none" none)
fi
if [ "$TRACKER" = ask ]; then
  TRACKER=none
fi
case $TRACKER in
  jira) TRACKER_LABEL=Jira ;;
  github) TRACKER_LABEL="GitHub issues" ;;
  linear) TRACKER_LABEL=Linear ;;
  none) TRACKER_LABEL="your issue tracker" ;;
  *) die "tracker must be jira, github, linear, or none" ;;
esac
if [ "$AUTO_ATTACH" = ask ] && [ "$SKIP_INDEX" -eq 0 ]; then
  AUTO_ATTACH=$(yes_no "Link playbooks into Cursor's rules folder, so playbooks with a globs line attach to matching files?" no)
fi

# ---- Python environment and pinned dependencies -----------------------------

# Use the operating system's certificate store, so corporate TLS inspection works.
export UV_SYSTEM_CERTS=1
if command -v uv >/dev/null 2>&1; then
  UV=$(command -v uv)
elif [ -x "$HOME_DIR/.local/bin/uv" ]; then
  UV=$HOME_DIR/.local/bin/uv
fi
if usable_python "$VENV/bin/python"; then
  PYTHON_BIN=$VENV/bin/python
elif ! find_python; then
  BREW=$(command -v brew || true)
  if [ "$(uname -m)" = arm64 ] && [ -x /opt/homebrew/bin/brew ]; then BREW=/opt/homebrew/bin/brew; fi
  if [ -z "$UV" ] && [ "$(uname -s)" = Darwin ] && [ -n "$BREW" ]; then
    [ "$(yes_no "Install Python 3.12 with Homebrew?" yes)" = yes ] || die "install Python 3.12 and rerun"
    "$BREW" install python@3.12 || die "Homebrew could not install Python 3.12"
    PYTHON_BIN=$("$BREW" --prefix python@3.12)/bin/python3.12
  else
    if [ -z "$UV" ]; then
      [ "$(yes_no "Install uv to provision Python 3.12?" yes)" = yes ] || die "install Python 3.12 with SQLite extension support and rerun"
      curl -LsSf https://astral.sh/uv/install.sh | sh || die "the uv installer failed"
      UV=$HOME_DIR/.local/bin/uv
    fi
    "$UV" python install 3.12 || die "uv could not install Python 3.12"
    PYTHON_BIN=$("$UV" python find --managed-python 3.12)
  fi
fi
usable_python "$PYTHON_BIN" || die "Python 3.12 with SQLite FTS5 and extension loading is required"
"$PYTHON_BIN" "$KIT/scripts/check-paths.py" "$CTX_HOME" "$CONTEXT_DIR"

mkdir -p "$CTX_HOME"
if [ "$PYTHON_BIN" != "$VENV/bin/python" ]; then
  if [ -e "$VENV" ] || [ -L "$VENV" ]; then
    saved_env=$(mktemp -d "$CTX_HOME/venv-backup.XXXXXX")
    mv "$VENV" "$saved_env/venv"
    say "Preserved the incompatible environment at $saved_env/venv"
  fi
  say "Creating the Python 3.12 environment in $VENV"
  "$PYTHON_BIN" -m venv "$VENV" || die "could not create the kit environment"
fi
usable_python "$VENV/bin/python" || die "the kit environment requires Python 3.12 with SQLite FTS5 and extension loading"

say "Installing pinned, hash-checked dependencies"
if [ -n "$UV" ]; then
  "$UV" pip install --quiet --python "$VENV/bin/python" --require-hashes -r "$KIT/requirements.lock" \
    || die "dependency install failed. See docs/corporate-laptops.md"
  "$UV" pip install --quiet --python "$VENV/bin/python" --reinstall-package cursor-context-kit --no-deps "$KIT" \
    || die "could not install cursor-context-kit into the environment"
else
  "$VENV/bin/python" -m pip --version >/dev/null 2>&1 || "$VENV/bin/python" -m ensurepip
  "$VENV/bin/python" -m pip install --quiet --require-hashes -r "$KIT/requirements.lock" \
    || die "dependency install failed. See docs/corporate-laptops.md"
  "$VENV/bin/python" -m pip install --quiet --no-deps "$KIT" \
    || die "could not install cursor-context-kit into the environment"
fi

# ---- files: upgrade from any previous install, then place the new ones ------

if [ -f "$MANIFEST" ]; then
  say "Removing the previous install so this one starts clean"
  CTX_HOME=$CTX_HOME sh "$KIT/uninstall.sh" --yes --quiet
fi
: > "$MANIFEST"
chmod 600 "$MANIFEST"

TMP=$(mktemp -d "${TMPDIR:-/tmp}/cck-install.XXXXXX")
trap 'rm -rf "$TMP"' EXIT

{
  printf '%s\n' "# cursor-context-kit settings. Environment variables override these. Written by install.sh."
  printf 'context_dir = "%s"\n' "$CONTEXT_DIR"
  printf 'cursor_rules_dir = "%s"\n' "$RULES"
  printf "ticket_pattern = '%s'\n" '[A-Z][A-Z0-9]+-\d+'
  printf 'tracker = "%s"\n' "$TRACKER"
} > "$TMP/config.toml"
place_file "$TMP/config.toml" "$CONFIG"

{
  printf '%s\n' '#!/bin/sh' '# Stable entry point for ctx, written by install.sh. Agents call this path.'
  printf "CTX_HOME='%s'\nexport CTX_HOME\nCTX_CWD=\$PWD\nexport CTX_CWD\nexec '%s' \"\$@\"\n" "$CTX_HOME" "$VENV/bin/ctx"
} > "$TMP/ctx"
place_file "$TMP/ctx" "$LAUNCHER"
chmod 700 "$LAUNCHER"

say "Downloading the embedding model once (it is cached for offline use)"
fetch_model

if [ "$SKIP_INDEX" -eq 0 ] && [ ! -d "$CONTEXT_DIR" ]; then
  mkdir -p "$CONTEXT_DIR"
  chmod 700 "$CONTEXT_DIR"
  {
    printf '%s\n' '# Your context folder' '' \
      'Keep text context files here. Capture writes one .mdc playbook per repository, for example acme-api.mdc.' \
      'Playbooks are searched with /ctx-context. Cursor does not load them into every chat.' '' \
      'You do not have to write playbooks by hand. After a task is fully done, type /ctx-context Capture context' \
      'in that chat, and the agent writes what the task taught into the playbook for that repo.' \
      'For the next related task, start a new chat on a cheap model and type /ctx-context <task> --repo <repo>.' '' \
      'To start or edit a playbook by hand, use this template:' '' '```markdown'
    cat "$KIT/templates/playbook.mdc"
    printf '%s\n' '```'
  } > "$CONTEXT_DIR/README.md"
fi

keep_dir_real "$SKILL_DIR"
render "$KIT/skills/ctx-context/SKILL.md" "$TMP/SKILL.md"
place_file "$TMP/SKILL.md" "$SKILL_DIR/SKILL.md"

mkdir -p "$RULES"
render "$KIT/rules/core/context-index.mdc" "$TMP/context-index.mdc"
place_file "$TMP/context-index.mdc" "$RULES/context-index.mdc"
if [ "$WORKFLOW" = yes ]; then
  for rule in "$KIT"/rules/workflow/*.mdc; do
    name=$(basename "$rule")
    render "$rule" "$TMP/$name"
    place_file "$TMP/$name" "$RULES/$name"
  done
fi
if [ "$AUTO_ATTACH" = yes ]; then
  for playbook in "$CONTEXT_DIR"/*.mdc; do
    [ -e "$playbook" ] || continue
    link_playbook "$playbook"
  done
fi

# The map is generated by ctx, so record it here. Back up a real file that is already there.
MAP_BACKED_UP=no
if [ -e "$RULES/context-map.mdc" ] || [ -L "$RULES/context-map.mdc" ]; then
  backup_existing "$RULES/context-map.mdc"
  MAP_BACKED_UP=yes
fi
# Install always prepares the index that the generated config points to.
unset CTX_RULES CTX_CONTEXT_DIR CTX_INDEX_DB
mkdir -p "$CTX_HOME/data"
: > "$CTX_HOME/data/index.db.pending"
if [ "$SKIP_INDEX" -eq 1 ]; then
  say "Skipping initial indexing. Run $LAUNCHER reindex and $LAUNCHER map when ready."
  set -- map --empty
else
  say "Indexing existing context files in $CONTEXT_DIR"
  "$LAUNCHER" reindex
  set -- map
fi
if "$LAUNCHER" "$@"; then
  printf 'created\t%s\n' "$RULES/context-map.mdc" >> "$MANIFEST"
else
  say "The playbook map is over its size limit (too many playbooks to list), so it was not written. Merge small playbooks, then run $LAUNCHER map."
  if [ "$MAP_BACKED_UP" = yes ] && [ ! -e "$RULES/context-map.mdc" ] && [ ! -L "$RULES/context-map.mdc" ]; then
    mv "$RULES/context-map.mdc.cck-backup" "$RULES/context-map.mdc"
    grep -vF "backup$(printf '\t')$RULES/context-map.mdc$(printf '\t')" "$MANIFEST" > "$TMP/manifest" || true
    cat "$TMP/manifest" > "$MANIFEST"
    say "Your previous context-map.mdc was put back."
  fi
fi

say ""
"$LAUNCHER" doctor || die "post-install checks failed; run $LAUNCHER doctor"

say ""
say "cursor-context-kit $("$LAUNCHER" --version) installed."
say "  Playbooks:  $CONTEXT_DIR"
say "  Command:    $LAUNCHER"
say "  Skill:      $SKILL_DIR"
say "  Uninstall:  $KIT/uninstall.sh"
say ""
say "Next steps"
say "  1. Restart Cursor so it loads the new rules and skill."
say "  2. Add $LAUNCHER to Cursor's Auto-Run allowlist (Settings, Agents, Auto-Run)."
say "  3. Do your first task on a project the way you always do."
say "     When you decide it is fully done (testing is optional), type in that chat:"
say "       /ctx-context Capture context"
say "     This saves what the task taught into a playbook in $CONTEXT_DIR"
say "  4. For every related task after that, start a new chat on a cheap model (Composer or Haiku-class) and type:"
say "       /ctx-context <your task> --repo <repo>"
say "     It fetches the playbook sections and recommends which model to switch to for the work."
