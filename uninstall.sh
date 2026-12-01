#!/bin/sh
# Undo install.sh. Removes the files it created and puts back the files it replaced.
# Never touches your playbook folder. The search index, model and Python environment stay
# in ~/.cursor/context-index unless you pass --purge.
#
#   ./uninstall.sh            remove the skill, rules, launcher, and links
#   ./uninstall.sh --purge    also delete ~/.cursor/context-index (index, model, environment)
set -eu

usage() {
  cat <<'EOF'
Usage: ./uninstall.sh [--purge] [--yes]

  --purge   also delete ~/.cursor/context-index: the search index, model, and Python environment.
            Your playbook folder is never deleted.
  --yes     do not ask before --purge
  --quiet   print nothing on success (used by install.sh when upgrading)
EOF
}

HOME_DIR=${HOME:?HOME must be set}
CTX_HOME=${CTX_HOME:-$HOME_DIR/.cursor/context-index}
MANIFEST=$CTX_HOME/manifest.tsv
TAB=$(printf '\t')
PURGE=0
ASSUME_YES=0
QUIET=0

while [ $# -gt 0 ]; do
  case $1 in
    --purge) PURGE=1; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --quiet) QUIET=1; shift ;;
    --help|-h) usage; exit 0 ;;
    *) printf 'uninstall: unknown option: %s\n' "$1" >&2; exit 1 ;;
  esac
done

say() { [ "$QUIET" -eq 1 ] || printf '%s\n' "$*"; }

if [ "$PURGE" -eq 1 ]; then
  checker=$CTX_HOME/.venv/bin/python
  if [ ! -x "$checker" ]; then checker=python3; fi
  script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
  "$checker" "$script_dir/scripts/check-paths.py" "$CTX_HOME" || exit 1
  if [ "$ASSUME_YES" -eq 0 ]; then
    if ! ( : < /dev/tty ) 2>/dev/null; then
      printf 'uninstall: --purge needs --yes when there is no terminal\n' >&2
      exit 1
    fi
    printf 'Delete %s, including the search index and model? (yes/no) [no]: ' "$CTX_HOME" > /dev/tty
    answer=""
    IFS= read -r answer < /dev/tty || true
    if [ "$answer" != yes ]; then
      say "Kept $CTX_HOME."
      exit 0
    fi
  fi
fi

if [ -f "$MANIFEST" ]; then
  # 1. Remove what install.sh created. Empty parent folders go with them, if nothing else is there.
  awk -F "$TAB" '$1 == "created" { print $2 }' "$MANIFEST" | while IFS= read -r path; do
    if [ -e "$path" ] || [ -L "$path" ]; then
      rm -f "$path"
      say "removed $path"
    fi
    rmdir "$(dirname "$path")" 2>/dev/null || true
  done

  # 2. Put back the files install.sh moved aside.
  awk -F "$TAB" '$1 == "backup" { print $2 "\t" $3 }' "$MANIFEST" | while IFS="$TAB" read -r original saved; do
    if [ -e "$saved" ] || [ -L "$saved" ]; then
      mv -f "$saved" "$original"
      say "restored $original"
    fi
  done

  # 3. Recreate the symlinks install.sh replaced.
  awk -F "$TAB" '$1 == "link" { print $2 "\t" $3 }' "$MANIFEST" | while IFS="$TAB" read -r path target; do
    if [ -d "$path" ] && [ ! -L "$path" ]; then
      rmdir "$path" 2>/dev/null || true
    fi
    if ! ln -s "$target" "$path" 2>/dev/null; then
      printf 'uninstall: could not relink %s to %s (folder not empty?)\n' "$path" "$target" >&2
      continue
    fi
    say "relinked $path -> $target"
  done

  rm -f "$MANIFEST"
else
  say "No install record at $MANIFEST. Nothing to remove."
fi

if [ "$PURGE" -eq 1 ]; then
  rm -rf "$CTX_HOME"
  say "deleted $CTX_HOME"
fi
say "Your playbook folder was not touched."
