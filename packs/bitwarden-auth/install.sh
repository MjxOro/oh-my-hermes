#!/bin/sh
# Install the bitwarden-auth pack into a Hermes home: the two skills, the bitwarden-guard plugin and
# the `bwx` command. Safe to run again; it only adds what is missing and links back to this checkout,
# so `git pull` updates everything in place.
set -eu

PACK_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
HERMES_HOME=${HERMES_HOME:-$HOME/.hermes}
BIN_DIR=${BWX_BIN_DIR:-$HOME/.local/bin}
SKILLS_DIR=$PACK_DIR/skills
PLUGIN=bitwarden-guard
BWX=$SKILLS_DIR/security/bitwarden-cli-secrets/scripts/bwx.py

say() { printf '%s\n' "$*"; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }

command -v hermes >/dev/null 2>&1 || die "hermes is not on PATH: install Hermes Agent first"
command -v python3 >/dev/null 2>&1 || die "python3 is required"
export HERMES_HOME

# 1. Skills: add this pack's skills directory to skills.external_dirs.
current=$(hermes config get skills.external_dirs 2>/dev/null || true)
wanted=$(printf '%s\n' "$current" | python3 -c '
import json, sys
dirs = []
for line in sys.stdin:
    line = line.strip()
    if line.startswith("- "):
        dirs.append(line[2:].strip().strip("\"'"'"'"))
pack = sys.argv[1]
print("" if pack in dirs else json.dumps(dirs + [pack]))
' "$SKILLS_DIR")
if [ -n "$wanted" ]; then
  hermes config set skills.external_dirs "$wanted" >/dev/null
  say "skills   registered $SKILLS_DIR"
else
  say "skills   already registered"
fi

# 2. Plugin: link it into the Hermes plugins directory and enable it.
mkdir -p "$HERMES_HOME/plugins"
link=$HERMES_HOME/plugins/$PLUGIN
if [ -L "$link" ] || [ ! -e "$link" ]; then
  ln -sfn "$PACK_DIR/plugins/$PLUGIN" "$link"
else
  die "$link exists and is not a link to this pack: move it aside, then run this again"
fi
hermes plugins enable --no-allow-tool-override "$PLUGIN" >/dev/null
say "plugin   $PLUGIN linked and enabled"

# 3. bwx on PATH.
mkdir -p "$BIN_DIR"
chmod +x "$BWX"
ln -sfn "$BWX" "$BIN_DIR/bwx"
say "command  $BIN_DIR/bwx"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) say "         add $BIN_DIR to your PATH (and to the Hermes gateway's) so the agent can run bwx" ;;
esac

# 4. What the person still has to do.
say ""
if ! command -v bw >/dev/null 2>&1; then
  say "Next: install the Bitwarden CLI (brew install bitwarden-cli, or npm install -g @bitwarden/cli),"
  say "      then run: bw login && bwx unlock"
else
  state=$("$BIN_DIR/bwx" status 2>/dev/null || true)
  case "$state" in
    *"vault unlocked"*) say "Bitwarden CLI is unlocked: ready." ;;
    *unauthenticated*) say "Next: bw login   (email, master password, 2FA), then: bwx unlock" ;;
    *) say "Next: bwx unlock   (asks for your master password once; the session stays in the OS keychain)" ;;
  esac
fi
say "For website passkeys: install the Bitwarden browser extension in the browser Hermes drives and log in to it."
say "Then restart Hermes so it loads the plugin and skills: hermes gateway restart  (or restart your hermes session)"
