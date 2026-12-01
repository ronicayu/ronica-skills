#!/usr/bin/env bash
#
# Install the Taskgraph app as a versioned copy and point ~/.taskgraph/app/current at it.
#
#   install.sh             copy VERSION, server/ and dist/ of this checkout to ~/.taskgraph/app/versions/<version>-<commit>,
#                          switch `current`, write the launchd plist when it is missing or differs, write a minimal ~/.taskgraph/serve.toml
#                          (the owner as the one operator) when there is none, run the check, and print the launchctl lines to run.
#                          It never runs launchctl itself and never changes an existing serve.toml.
#   install.sh --check     only the check: Python 3.11, the tg contract, the projects it finds, gh under a launchd-like environment
#   install.sh --rollback  point `current` at the version before it (again and again: one step further back each time) and print the kickstart line
#
# An install never replaces a version folder that exists, because it may be the running one: installing the same version and commit again
# makes <version>-<commit>-2. Restart the app after every install: launchctl kickstart -k gui/$UID/local.taskgraph-app
#
# Environment: TASKGRAPH_APP_PYTHON names the interpreter (default: /opt/homebrew/bin/python3.11, then python3 when it is 3.11 or later).
# Everything is written under $HOME, so HOME=<folder> install.sh tries it out without touching the real one.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/.." && pwd)"
app="$HOME/.taskgraph/app"
agents="$HOME/Library/LaunchAgents"
label="local.taskgraph-app"
keep=3

die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }

python_ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; }

find_python() {
  local candidate
  for candidate in "${TASKGRAPH_APP_PYTHON:-}" /opt/homebrew/bin/python3.11 "$(command -v python3.11 || true)" "$(command -v python3 || true)"; do
    if [[ -n $candidate && -x $candidate ]] && python_ok "$candidate"; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  die "Python 3.11 or later not found. Install it (brew install python@3.11) or set TASKGRAPH_APP_PYTHON."
}

# The version folder before the one `current` names, newest first (a folder still being built is not one). Without a current: the newest.
previous_version() {
  local current="" dir seen=0
  [[ -L $app/current ]] && current="$(basename "$(readlink "$app/current")")"
  # shellcheck disable=SC2012
  for dir in $(ls -1t "$app/versions" 2>/dev/null); do
    [[ $dir == *.tmp ]] && continue
    if [[ -z $current ]] || (( seen )); then
      printf '%s\n' "$dir"
      return 0
    fi
    [[ $dir == "$current" ]] && seen=1
  done
  return 1
}

switch_current() {  # an atomic replace of the symlink
  "$py" -c 'import os, sys; tmp = sys.argv[2] + ".new"; os.path.lexists(tmp) and os.unlink(tmp); os.symlink(sys.argv[1], tmp); os.replace(tmp, sys.argv[2])' "$1" "$app/current"
}

mode="install"
case "${1:-}" in
  "") ;;
  --check) mode="check" ;;
  --rollback) mode="rollback" ;;
  -h|--help) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | grep '^#' | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) die "unknown option $1 (try --help)" ;;
esac

py="$(find_python)"

if [[ $mode == check ]]; then
  exec "$py" "$root/server/taskgraph-app" --check
fi

if [[ $mode == rollback ]]; then
  [[ -L $app/current ]] || die "nothing is installed ($app/current is missing)"
  back="$(previous_version)" || die "there is no earlier version in $app/versions"
  switch_current "versions/$back"
  printf 'current is now %s\n' "$back"
  printf 'Restart the app:  launchctl kickstart -k gui/$UID/%s\n' "$label"
  exit 0
fi

[[ -f $root/VERSION && -d $root/server && -f $root/dist/index.html ]] || die "$root is not a complete app checkout (VERSION, server/ and dist/ are needed)"
version="$(tr -d '[:space:]' < "$root/VERSION")"
commit="$(git -C "$root" rev-parse --short HEAD 2>/dev/null || printf 'nogit')"
name="$version-$commit"
# A folder that exists is never replaced, because it may be the live one: the copy gets a fresh name.
n=1
while [[ -e $app/versions/$name ]]; do
  n=$((n + 1))
  name="$version-$commit-$n"
done
target="$app/versions/$name"

umask 077
mkdir -p "$app/versions"
chmod 700 "$app" "$app/versions"
build="$app/incoming.$$"  # outside versions/, so a rollback never sees a half-built copy
rm -rf "$build"
mkdir -p "$build"
cp "$root/VERSION" "$build/VERSION"
cp -R "$root/server" "$build/server"
cp -R "$root/dist" "$build/dist"
find "$build" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$build" -type d -exec chmod 700 {} +
mv "$build" "$target"
touch "$target"
switch_current "versions/$name"
printf 'installed %s in %s\n' "$name" "$app/versions"

# keep the newest versions; never the one that current names
count=0
# shellcheck disable=SC2012
for dir in $(ls -1t "$app/versions"); do
  count=$((count + 1))
  if (( count > keep )) && [[ $dir != "$name" ]]; then
    rm -rf "${app:?}/versions/$dir"
  fi
done

plist="$agents/$label.plist"
mkdir -p "$agents"
wanted="$("$py" -c '
import sys
from xml.sax.saxutils import escape
text = open(sys.argv[1], encoding="utf-8").read()
print(text.replace("@PYTHON@", escape(sys.argv[2])).replace("@HOME@", escape(sys.argv[3])).rstrip("\n"))' "$here/$label.plist.in" "$py" "$HOME")"
if [[ ! -f $plist ]] || [[ "$(cat "$plist")" != "$wanted" ]]; then
  printf '%s\n' "$wanted" > "$plist"
  printf 'wrote %s\n' "$plist"
fi

# A fresh machine has no serve.toml: name the owner as the one operator, so the page answers decisions at 127.0.0.1 (trust_localhost is on by default).
serve="$HOME/.taskgraph/serve.toml"
if [[ -e $serve ]]; then
  printf 'serve.toml: left alone (%s)\n' "$serve"
else
  login="$(git config --global user.email 2>/dev/null || true)"
  login="${login:-${USER:-$(id -un)}}"
  mkdir -p "$HOME/.taskgraph"
  "$py" -c 'import json, sys; sys.stdout.write("[deciders]\noperator = [" + json.dumps(sys.argv[1]) + "]\n")' "$login" > "$serve"
  chmod 600 "$serve"
  printf 'serve.toml: wrote %s (operator %s)\n' "$serve" "$login"
fi

status=0
"$py" "$app/current/server/taskgraph-app" --check || status=$?

cat <<LINES

To start it (first time, the switch from the old tg serve job):
  launchctl bootout gui/\$UID/local.taskgraph-serve
  launchctl bootstrap gui/\$UID $plist
To restart it after an update:
  launchctl kickstart -k gui/\$UID/$label
LINES
exit "$status"
