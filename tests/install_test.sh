#!/bin/sh
# End-to-end install test. Runs install.sh and uninstall.sh against a temporary HOME, so the
# real ~/.cursor is never touched. Covers: fresh install, upgrade, backups, symlink safety,
# query, and clean uninstall.
#
#   sh tests/install_test.sh
#   CCK_MODELS=~/.cursor/context-index/models sh tests/install_test.sh   # reuse a cached model
set -eu

unset CDPATH
KIT=$(cd -- "$(dirname -- "$0")/.." && pwd)
REAL_HOME=$HOME
WORK=$(mktemp -d "${TMPDIR:-/tmp}/cck-install-test.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

# Keep uv's cache and managed Pythons in the real home, so the temporary HOME stays small.
export UV_CACHE_DIR="${UV_CACHE_DIR:-$REAL_HOME/.cache/uv}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$REAL_HOME/.local/share/uv/python}"

export HOME="$WORK/home"
mkdir -p "$HOME/.cursor"
CTX_HOME=$HOME/.cursor/context-index
PLAYBOOKS=$WORK/playbooks
pass() { printf 'ok: %s\n' "$1"; }
fail() { printf 'FAIL: %s\n' "$1" >&2; exit 1; }
check() { if eval "$2"; then pass "$1"; else fail "$1"; fi; }

# Reuse a cached embedding model when one is given, so the test does not download it again.
if [ -n "${CCK_MODELS:-}" ]; then
  mkdir -p "$CTX_HOME"
  cp -R "$CCK_MODELS" "$CTX_HOME/models"
fi

# A previous install from the old kit: the skill folder is a symlink into another repo.
OLD_KIT=$WORK/old-kit
mkdir -p "$OLD_KIT/skills/ctx-context"
printf 'OLD SKILL\n' > "$OLD_KIT/skills/ctx-context/SKILL.md"
mkdir -p "$HOME/.cursor/skills"
ln -s "$OLD_KIT/skills/ctx-context" "$HOME/.cursor/skills/ctx-context"
# A real context-map.mdc that the user made, which must be backed up and then restored.
mkdir -p "$HOME/.cursor/rules"
printf 'USER MAP\n' > "$HOME/.cursor/rules/context-map.mdc"

# Reproduce the original stale environment. Use a real 3.11 when available.
mkdir -p "$CTX_HOME/.venv/bin"
if command -v python3.11 >/dev/null 2>&1; then
  python3.11 -m venv --without-pip "$CTX_HOME/.venv"
else
  printf '#!/bin/sh\nexit 1\n' > "$CTX_HOME/.venv/bin/python"
  chmod 700 "$CTX_HOME/.venv/bin/python"
fi

# ---- 1. fresh install, unattended ----------------------------------------------------------
"$KIT/install.sh" --yes --context-dir "$PLAYBOOKS" --tracker jira > "$WORK/install1.log" 2>&1 \
  || { cat "$WORK/install1.log"; fail "install.sh failed"; }
pass "install.sh completed"
check "incompatible environment was preserved" "grep -q 'Preserved the incompatible environment' '$WORK/install1.log'"
"$CTX_HOME/.venv/bin/python" -c 'import sys, sqlite3; assert sys.version_info[:2] == (3, 12); sqlite3.connect(":memory:").enable_load_extension(True)'
pass "locked Python with loadable SQLite extensions"

check "old skill folder was NOT written through" \
  "[ \"\$(cat '$OLD_KIT/skills/ctx-context/SKILL.md')\" = 'OLD SKILL' ]"
check "skill folder is now a real folder" "[ -d '$HOME/.cursor/skills/ctx-context' ] && [ ! -L '$HOME/.cursor/skills/ctx-context' ]"
check "skill has the launcher path, no placeholder" \
  "grep -q '$CTX_HOME/ctx' '$HOME/.cursor/skills/ctx-context/SKILL.md' && ! grep -q '__CTX_LAUNCHER__' '$HOME/.cursor/skills/ctx-context/SKILL.md'"
check "launcher is executable" "[ -x '$CTX_HOME/ctx' ]"
check "config.toml points at the playbook folder" "grep -q 'context_dir = \"$PLAYBOOKS\"' '$CTX_HOME/config.toml'"
check "core rule installed" "[ -f '$HOME/.cursor/rules/context-index.mdc' ]"
check "workflow rules installed with the tracker name" \
  "[ -f '$HOME/.cursor/rules/ticket-workflow.mdc' ] && grep -q 'Tracker: Jira' '$HOME/.cursor/rules/ticket-workflow.mdc'"
check "user's context-map.mdc was backed up" "[ -f '$HOME/.cursor/rules/context-map.mdc.cck-backup' ]"
check "playbook map written and current" "'$CTX_HOME/ctx' map --check >/dev/null"
check "playbook folder created with a README and no .mdc files" \
  "[ -f '$PLAYBOOKS/README.md' ] && [ -z \"\$(ls '$PLAYBOOKS'/*.mdc 2>/dev/null)\" ]"
check "manifest written" "[ -s '$CTX_HOME/manifest.tsv' ]"
check "next steps explain capture and the cheap-model fetch" \
  "grep -q '/ctx-context Capture context' '$WORK/install1.log' && grep -q 'recommends which model' '$WORK/install1.log'"
check "playbook folder README explains capture" "grep -q 'Capture context' '$PLAYBOOKS/README.md'"
check "skill has both modes and no install placeholders" \
  "grep -q '^## Capture' '$HOME/.cursor/skills/ctx-context/SKILL.md' && grep -q 'Recommended model for this task' '$HOME/.cursor/skills/ctx-context/SKILL.md' && ! grep -qE '__[A-Z_]+__' '$HOME/.cursor/skills/ctx-context/SKILL.md'"

# ---- 2. search works on a playbook the user adds --------------------------------------------
cp "$KIT/examples/context/acme-api.mdc" "$PLAYBOOKS/"
"$CTX_HOME/ctx" reindex > /dev/null 2>&1
# shellcheck disable=SC2034 # RESULT is read by the eval'd check below
RESULT=$("$CTX_HOME/ctx" query 'add a retry for card processor timeouts' --repo acme-api 2>/dev/null)
check "query returns the matching section with a citation" \
  "printf '%s' \"\$RESULT\" | grep -q 'source: acme-api.mdc#.*Payments retry policy'"

# A skipped upgrade must not expose an old index, even if the context folder changes.
FUTURE=$WORK/deferred
"$KIT/install.sh" --yes --skip-index --no-workflow --context-dir "$FUTURE" > "$WORK/skip.log" 2>&1
test ! -e "$FUTURE" || fail "skip created the selected folder"
"$CTX_HOME/ctx" query 'card processor' | grep -q 'Run ctx reindex' || fail "skip exposed a stale index"
pass "skip leaves the folder alone and defers searches"

mkdir -p "$PLAYBOOKS/notes"
printf 'Amber switch controls release readiness.\n' > "$PLAYBOOKS/notes/release.txt"
# ---- 3. upgrade in place: second run keeps one backup and the same files ---------------------
"$KIT/install.sh" --yes --context-dir "$PLAYBOOKS" --tracker jira > "$WORK/install2.log" 2>&1 \
  || { cat "$WORK/install2.log"; fail "second install.sh failed"; }
grep -q 'Indexing existing context files' "$WORK/install2.log" || fail "missing import status"
"$CTX_HOME/ctx" query 'amber release readiness' | grep -q 'source: notes/release.txt#' || fail "installer missed existing text"
pass "nested plain text searchable on first query"
check "upgrade keeps the original user map backup" \
  "[ \"\$(cat '$HOME/.cursor/rules/context-map.mdc.cck-backup')\" = 'USER MAP' ]"
check "upgrade keeps the old-kit link untouched" \
  "[ \"\$(cat '$OLD_KIT/skills/ctx-context/SKILL.md')\" = 'OLD SKILL' ]"
check "playbook still searchable after upgrade" \
  "'$CTX_HOME/ctx' query 'add a retry for card processor timeouts' --repo acme-api 2>/dev/null | grep -q 'source: acme-api.mdc'"

# ---- 4. uninstall: remove what we added, restore what we replaced --------------------------
"$KIT/uninstall.sh" --yes > "$WORK/uninstall.log" 2>&1 || { cat "$WORK/uninstall.log"; fail "uninstall.sh failed"; }
check "skill symlink restored to the old kit" \
  "[ -L '$HOME/.cursor/skills/ctx-context' ] && [ \"\$(readlink '$HOME/.cursor/skills/ctx-context')\" = '$OLD_KIT/skills/ctx-context' ]"
check "user's context-map.mdc restored" "[ \"\$(cat '$HOME/.cursor/rules/context-map.mdc')\" = 'USER MAP' ]"
check "our rules removed" "[ ! -e '$HOME/.cursor/rules/context-index.mdc' ] && [ ! -e '$HOME/.cursor/rules/ticket-workflow.mdc' ]"
check "launcher removed" "[ ! -e '$CTX_HOME/ctx' ]"
check "playbook folder untouched" "[ -f '$PLAYBOOKS/acme-api.mdc' ] && [ -f '$PLAYBOOKS/README.md' ]"
check "index and environment kept without --purge" "[ -d '$CTX_HOME/.venv' ]"
check "manifest cleared" "[ ! -e '$CTX_HOME/manifest.tsv' ]"

# ---- 5. a map over its size limit puts the user's map back; purge removes the index ----------
i=0
while [ "$i" -lt 120 ]; do
  printf -- '---\nalwaysApply: false\n---\n\n# Notes %s\n\n- Filler.\n' "$i" > "$PLAYBOOKS/filler-playbook-number-$i.mdc"
  i=$((i + 1))
done
"$KIT/install.sh" --yes --context-dir "$PLAYBOOKS" --no-workflow > "$WORK/install3.log" 2>&1 \
  || { cat "$WORK/install3.log"; fail "third install.sh failed"; }
check "--no-workflow skips the workflow rules" "[ ! -e '$HOME/.cursor/rules/ticket-workflow.mdc' ]"
check "a failed map puts the user's map back" \
  "[ \"\$(cat '$HOME/.cursor/rules/context-map.mdc')\" = 'USER MAP' ] && [ ! -e '$HOME/.cursor/rules/context-map.mdc.cck-backup' ]"
"$KIT/uninstall.sh" --purge --yes > "$WORK/purge.log" 2>&1 || { cat "$WORK/purge.log"; fail "purge failed"; }
check "purge removed the context-index folder" "[ ! -e '$CTX_HOME' ]"
check "purge still left the playbook folder" "[ -f '$PLAYBOOKS/acme-api.mdc' ]"
check "purge kept the user's map" "[ \"\$(cat '$HOME/.cursor/rules/context-map.mdc')\" = 'USER MAP' ]"

printf 'all install checks passed\n'
