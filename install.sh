#!/bin/bash
# Install or update Coding Agent Status Bar: the menu bar app, its Claude Code, Codex,
# Antigravity and Cursor hooks, and its OpenCode plugin.
#
# Everything it needs is copied to ~/.local/share/coding-agent-status-bar and runs from there, so
# the folder you run this from can be moved or deleted afterwards. The copy includes this script;
# run it from there to repair the install or to add an app you installed later.
set -euo pipefail

APP_NAME="Coding Agent Status Bar"
EXEC_NAME="CodingAgentStatusBar"
BUNDLE_ID="io.github.haoyangzhang99.CodingAgentStatusBar"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
APP_DIR="$HOME/Applications"
APP="$APP_DIR/$APP_NAME.app"
# The same rule as the app, plugin and hook scripts: $XDG_CONFIG_HOME if it's an absolute path.
DEFAULT_CONFIG_HOME="$HOME/.config"
case "${XDG_CONFIG_HOME:-}" in
    /*) CONFIG_HOME="${XDG_CONFIG_HOME%/}" ;;
    *) CONFIG_HOME="$DEFAULT_CONFIG_HOME" ;;
esac
PLUGIN_DIR="$CONFIG_HOME/opencode/plugins"
PLUGIN="$PLUGIN_DIR/coding-agent-status-bar.js"
MARKER="Installed by Coding Agent Status Bar"
CONFIG_DIR="$CONFIG_HOME/coding-agent-status-bar"
# The same rule for $XDG_DATA_HOME.
DEFAULT_DATA_HOME="$HOME/.local/share"
case "${XDG_DATA_HOME:-}" in
    /*) DATA_HOME="${XDG_DATA_HOME%/}" ;;
    *) DATA_HOME="$DEFAULT_DATA_HOME" ;;
esac
DATA_DIR="$DATA_HOME/coding-agent-status-bar"
PYTHON_VERSION="${CASB_PYTHON:-3.12}"
LAUNCH=1

usage() {
    cat <<EOF
Usage: install.sh [--no-launch]

Installs or updates "$APP_NAME":
  - copies what it needs to ~/.local/share/coding-agent-status-bar
  - builds "$APP_NAME.app" into ~/Applications
  - adds hooks for Claude Code (~/.claude/settings.json), Codex
    (~/.codex/hooks.json), Antigravity (~/.gemini/config/hooks.json) and Cursor
    (~/.cursor/hooks.json), and a plugin for OpenCode
    (~/.config/opencode/plugins), for those you have

Uses XDG_DATA_HOME, XDG_CONFIG_HOME, CLAUDE_CONFIG_DIR and CODEX_HOME instead of
~/.local/share, ~/.config, ~/.claude and ~/.codex if you set them.
Requires macOS, uv, and Xcode Command Line Tools.

  --no-launch   Install without starting the app afterwards.
EOF
}

for arg in "$@"; do
    case "$arg" in
        --no-launch) LAUNCH=0 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

step() { printf '\n==> %s\n' "$*"; }
warn() { printf 'Warning: %s\n' "$*" >&2; }
fail() { printf '\nError: %s\n' "$*" >&2; exit 1; }

# Stop only the copy installed at the given app path, never another build of the app.
# Usage: stop_installed_app <app path> <executable name>
stop_installed_app() {
    local pid
    for pid in $(pgrep -f "/Contents/MacOS/$2" 2>/dev/null || true); do
        case "$(ps -o command= -p "$pid" 2>/dev/null)" in
            "$1/Contents/MacOS/$2"*)
                WAS_RUNNING=1
                kill "$pid" 2>/dev/null || true
                for _ in 1 2 3 4 5 6 7 8 9 10; do
                    kill -0 "$pid" 2>/dev/null || break
                    sleep 0.5
                done
                ;;
        esac
    done
}

# Put a folder in place of another one. The two trade places in a single step, so a hook that runs
# meanwhile always finds its script. Without an existing folder, it's just moved there. Some file
# systems, such as network ones, can't do that; there the one to replace is moved to <aside> first.
# Usage: swap <new folder> <folder to replace> <aside>
swap() {
    /usr/bin/python3 -I -S - "$@" <<'EOF'
import ctypes, os, sys

new, old, aside = map(os.fsencode, sys.argv[1:])
RENAME_SWAP = 2
if not os.path.lexists(old):
    os.rename(new, old)
elif ctypes.CDLL(None).renamex_np(new, old, RENAME_SWAP) != 0:
    os.rename(old, aside)
    os.rename(new, old)
    os.rename(aside, new)
EOF
}

# Runs however the script ends. Unless the new version is in place, the previous one is put back.
# What's put back follows from what's on disk, not from what the script got to record, so that it
# also works when the script is stopped halfway through a step.
WORK=""
WAS_RUNNING=0
HAD_DATA=0
HAD_APP=0
RAN_FROM_PROJECT=0
REPLACING=0
COMPLETE=0
put_back() {
    [ "$REPLACING" = 1 ] || return 0
    # The app. Moving it aside is a rename within one folder, so it's either still in place or
    # entirely there.
    if [ -d "$OLD_APP" ]; then
        rm -rf "$APP" && mv "$OLD_APP" "$APP" || return 1
    elif [ "$HAD_APP" = 0 ]; then
        rm -rf "$APP"
    fi
    # The files. The new copy has a mark of its own until it's complete.
    if [ -e "$DATA_DIR/$MARK" ]; then
        if [ -e "$NEW" ]; then
            # Swapped: the previous copy is where the new one was built.
            swap "$NEW" "$DATA_DIR" "$ASIDE" || return 1
        elif [ -e "$ASIDE" ]; then
            rm -rf "$DATA_DIR" && mv "$ASIDE" "$DATA_DIR" || return 1
        else
            rm -rf "$DATA_DIR"
        fi
    elif [ -e "$ASIDE" ] && [ ! -e "$DATA_DIR" ]; then
        mv "$ASIDE" "$DATA_DIR" || return 1
    fi
}
finish() {
    local status=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [ "$COMPLETE" = 0 ]; then
        if ! put_back; then
            echo "Could not put back the previous version. Its files are in $WORK, and its app" >&2
            echo "is in $OLD_APP if it's not in $APP_DIR." >&2
            WORK=""
        elif [ -d "$APP" ]; then
            echo "The version you had is still installed and still works." >&2
        fi
    fi
    if [ "$status" != 0 ] && [ "$WAS_RUNNING" = 1 ] && [ "$LAUNCH" = 1 ]; then
        open "$APP" || true
    fi
    if [ -n "$WORK" ]; then rm -rf "$WORK"; fi
    exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

step "Checking requirements"
[ "$(uname -s)" = Darwin ] || fail "Coding Agent Status Bar only runs on macOS."
command -v uv >/dev/null 2>&1 ||
    fail "uv is required. Install it with 'brew install uv' (see https://docs.astral.sh/uv/), then run this again."
xcode-select -p >/dev/null 2>&1 ||
    fail "Xcode Command Line Tools are required. Run 'xcode-select --install', then run this again."
case "$DATA_DIR" in
    *\"*|*\\*) fail "XDG_DATA_HOME can't contain quotes or backslashes: $DATA_HOME" ;;
esac
case "$CONFIG_HOME" in
    *\"*|*\\*) fail "XDG_CONFIG_HOME can't contain quotes or backslashes: $CONFIG_HOME" ;;
esac

# Everything is built and checked in a folder next to the installed copy, then swapped in.
step "Copying the app's files"
mkdir -p "$DATA_HOME" "$APP_DIR"
# Left by an install that was killed at once, which can't put anything back. Leave one that may
# still hold the previous version, or the files of one that is still running.
for folder in "$DATA_HOME"/.coding-agent-status-bar.??????; do
    [ -d "$folder" ] && [ -n "$(find "$folder" -maxdepth 0 -mmin +60)" ] || continue
    if [ -d "$DATA_DIR" ] && [ ! -e "$DATA_DIR/.new-${folder##*/}" ] && [ ! -e "$folder/previous" ]; then
        rm -rf "$folder"
    fi
done
# A previous app set aside by such an install, unless its files were kept to be put back.
for old_app in "$APP_DIR/.$EXEC_NAME-previous-".*.app; do
    folder="$DATA_HOME/${old_app#"$APP_DIR/.$EXEC_NAME-previous-"}"
    if [ -d "$old_app" ] && [ ! -e "${folder%.app}" ]; then rm -rf "$old_app"; fi
done
WORK="$(mktemp -d "$DATA_HOME/.coding-agent-status-bar.XXXXXX")"
NEW="$WORK/new"
ASIDE="$WORK/previous"
MARK=".new-${WORK##*/}"
# In the same folder, so that moving it aside is a single rename.
OLD_APP="$APP_DIR/.$EXEC_NAME-previous-${WORK##*/}.app"
mkdir -p "$NEW/assets"
touch "$NEW/$MARK"
for name in src integrations pyproject.toml uv.lock README.md LICENSE install.sh uninstall.sh; do
    cp -R "$REPO/$name" "$NEW/$name"
done
cp "$REPO/assets/AppIcon.icns" "$NEW/assets/AppIcon.icns"
find "$NEW" -name __pycache__ -type d -prune -exec rm -rf {} +

step "Installing Python $PYTHON_VERSION and dependencies"
# uv-managed Python ships the shared libpython that the native launcher embeds. The environment is
# relocatable, since it's moved into place with the rest.
(
    cd "$NEW"
    unset VIRTUAL_ENV
    export UV_PYTHON_PREFERENCE=only-managed UV_PROJECT_ENVIRONMENT="$NEW/.venv"
    uv venv --quiet --relocatable --python "$PYTHON_VERSION" .venv
    uv sync --no-dev --locked --no-editable --python "$PYTHON_VERSION"
)
PY="$NEW/.venv/bin/python"
[ -x "$PY" ] || fail "uv did not create $PY."

step "Building $APP_NAME.app"
INCLUDE="$("$PY" -c 'import sysconfig; print(sysconfig.get_path("include"))')"
LIBDIR="$("$PY" -c 'import sysconfig; print(sysconfig.get_config_var("LIBDIR"))')"
PYVER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
VERSION="$("$PY" -c 'import importlib.metadata as m; print(m.version("coding-agent-status-bar"))')"
[ -f "$LIBDIR/libpython$PYVER.dylib" ] || fail "libpython$PYVER.dylib not found in $LIBDIR."
# LIBDIR names a patch version, such as cpython-3.12.14-macos-aarch64-none, and so does the library's
# own install name. With a Python from `uv python install`, the environment uses uv's link for the
# minor version instead, which `uv python upgrade` moves to the new patch version. The app loads the
# library from the same place as the environment, so the two always match, and the app keeps
# starting after the old patch version is removed.
PYHOME="$(sed -n 's/^home = //p' "$NEW/.venv/pyvenv.cfg")"
LIBPYTHON="$LIBDIR/libpython$PYVER.dylib"
if [ -n "$PYHOME" ] && [ "${PYHOME%/bin}/lib/libpython$PYVER.dylib" -ef "$LIBPYTHON" ]; then
    LIBPYTHON="${PYHOME%/bin}/lib/libpython$PYVER.dylib"
fi
LINKED_NAME="$(otool -D "$LIBDIR/libpython$PYVER.dylib" | sed -n 2p)"
[ -n "$LINKED_NAME" ] || fail "Could not read the install name of $LIBDIR/libpython$PYVER.dylib."

STAGE="$WORK/$APP_NAME.app"
mkdir -p "$STAGE/Contents/MacOS" "$STAGE/Contents/Resources"
cp "$NEW/assets/AppIcon.icns" "$STAGE/Contents/Resources/AppIcon.icns"
# The Dock and Finder start the app without your shell's variables, so build the folder in.
CONFIG_FLAG=()
if [ "$CONFIG_HOME" != "$DEFAULT_CONFIG_HOME" ]; then
    CONFIG_FLAG=(-DSTATUS_BAR_CONFIG_HOME="\"$CONFIG_HOME\"")
fi
cat >"$STAGE/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>$APP_NAME</string>
    <key>CFBundleDisplayName</key>
    <string>$APP_NAME</string>
    <key>CFBundleIdentifier</key>
    <string>$BUNDLE_ID</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleExecutable</key>
    <string>$EXEC_NAME</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>$VERSION</string>
    <key>CFBundleVersion</key>
    <string>$VERSION</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>LSUIElement</key>
    <true/>
</dict>
</plist>
EOF
plutil -lint -s "$STAGE/Contents/Info.plist" || fail "Generated Info.plist is invalid."
# Usage: build_launcher <python to run the app with>
build_launcher() {
    clang -O2 "$NEW/integrations/launcher.m" -o "$STAGE/Contents/MacOS/$EXEC_NAME" \
        -framework Foundation -I"$INCLUDE" -L"$LIBDIR" -lpython"$PYVER" \
        -DPYTHON_EXECUTABLE="\"$1\"" ${CONFIG_FLAG[@]+"${CONFIG_FLAG[@]}"}
    install_name_tool -change "$LINKED_NAME" "$LIBPYTHON" "$STAGE/Contents/MacOS/$EXEC_NAME"
    codesign --force --sign - "$STAGE" 2>"$WORK/codesign.log" ||
        fail "Code signing failed: $(cat "$WORK/codesign.log")"
}
# Check the new version where it was built, before touching the installed one.
build_launcher "$PY"
"$STAGE/Contents/MacOS/$EXEC_NAME" --check || fail "The app failed its self-check."
build_launcher "$DATA_DIR/.venv/bin/python"

step "Installing to $DATA_DIR"
if [ -e "$DATA_DIR" ] || [ -L "$DATA_DIR" ]; then HAD_DATA=1; fi
if [ -e "$APP" ]; then
    HAD_APP=1
    # Versions before 1.0 ran from the project folder.
    if [ "$HAD_DATA" = 0 ]; then RAN_FROM_PROJECT=1; fi
fi
stop_installed_app "$APP" "$EXEC_NAME"
REPLACING=1
swap "$NEW" "$DATA_DIR" "$ASIDE"
PY="$DATA_DIR/.venv/bin/python"
if [ "$HAD_APP" = 1 ]; then mv "$APP" "$OLD_APP"; fi
mv "$STAGE" "$APP"
"$APP/Contents/MacOS/$EXEC_NAME" --check >/dev/null || fail "The app failed its self-check."
COMPLETE=1
rm -f "$DATA_DIR/$MARK"
rm -rf "$OLD_APP"
# An agent that started meanwhile may have opened the old version again.
stop_installed_app "$APP" "$EXEC_NAME"
echo "Installed $APP"

# This app was called OpenCode Status Bar before. Remove that install; the hook scripts
# replace its Codex and Claude Code hooks below.
LEGACY_APP="$APP_DIR/OpenCode Status Bar.app"
LEGACY_PLUGIN="$DEFAULT_CONFIG_HOME/opencode/plugins/opencode-status-bar.js"
LEGACY_CONFIG="$DEFAULT_CONFIG_HOME/opencode-status-bar"
if [ -d "$LEGACY_APP" ] || [ -e "$LEGACY_PLUGIN" ] || [ -d "$LEGACY_CONFIG" ]; then
    step "Removing OpenCode Status Bar, this app's previous name"
    stop_installed_app "$LEGACY_APP" OpenCodeStatusBar
    rm -rf "$LEGACY_APP"
    if [ -e "$LEGACY_PLUGIN" ] && grep -q "Installed by OpenCode Status Bar" "$LEGACY_PLUGIN"; then
        rm -f "$LEGACY_PLUGIN"
    fi
    if [ -e "$LEGACY_CONFIG/no-autolaunch" ]; then
        mkdir -p "$CONFIG_DIR"
        mv "$LEGACY_CONFIG/no-autolaunch" "$CONFIG_DIR/no-autolaunch"
    fi
    rm -rf "$LEGACY_CONFIG"
    echo "Removed the old app, plugin, and status files. Old logs stay in ~/Library/Logs/OpenCodeStatusBar."
fi

# Before XDG_CONFIG_HOME was read, everything went to ~/.config. Keep your choices from there.
OLD_CONFIG_DIR="$DEFAULT_CONFIG_HOME/coding-agent-status-bar"
if [ "$CONFIG_HOME" != "$DEFAULT_CONFIG_HOME" ] && [ -d "$OLD_CONFIG_DIR" ]; then
    step "Moving your settings to $CONFIG_DIR"
    mkdir -p "$CONFIG_DIR"
    chmod 700 "$CONFIG_DIR"
    for name in settings.json no-autolaunch; do
        if [ -e "$OLD_CONFIG_DIR/$name" ] && [ ! -e "$CONFIG_DIR/$name" ]; then
            mv "$OLD_CONFIG_DIR/$name" "$CONFIG_DIR/$name"
        fi
    done
    OLD_PLUGIN="$DEFAULT_CONFIG_HOME/opencode/plugins/coding-agent-status-bar.js"
    if [ -e "$OLD_PLUGIN" ] && grep -q "$MARKER" "$OLD_PLUGIN"; then
        rm -f "$OLD_PLUGIN"
    fi
fi

NEXT=()
HOOKS_FAILED=0
next_step() {
    local line
    for line in ${NEXT[@]+"${NEXT[@]}"}; do [ "$line" != "$1" ] || return 0; done
    NEXT+=("$1")
}
# Run a hook script's install command, and note what to do next if it changed anything.
# Usage: add_hooks <name> <script> <next step> [<next step if it replaced earlier hooks>]
add_hooks() {
    local output
    if ! output="$("$PY" "$DATA_DIR/integrations/coding-agent-status-bar-$2.py" install)"; then
        warn "Could not add the $1 hooks. The rest of the status bar still works."
        HOOKS_FAILED=1
        return
    fi
    printf '%s\n' "$output"
    case "$output" in
        *"Added the "*) next_step "$3" ;;
        *"Updated the "*) next_step "${4:-$3}" ;;
    esac
}

step "Installing the Claude Code hooks"
CLAUDE_NEXT="Claude Code: nothing to do. New sessions report their status."
add_hooks "Claude Code" claude "$CLAUDE_NEXT"
# Other profiles that already have the hooks, such as ~/.claude-work, so that they move along.
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
for file in "$HOME"/.claude*/settings.json; do
    folder="$(dirname "$file")"
    if [ "$folder" != "${CLAUDE_DIR%/}" ] &&
        grep -qs "status-bar-claude\.py" "$file"; then
        CLAUDE_CONFIG_DIR="$folder" add_hooks "Claude Code" claude "$CLAUDE_NEXT"
    fi
done

step "Installing the Codex hooks"
CODEX_NEXT="Codex: trust the hooks. Codex skips them until you do. Start a new Codex
  session, run /hooks and trust the Coding Agent Status Bar hooks."
CODEX_AGAIN="Codex: TRUST THE HOOKS AGAIN. Their commands changed, so Codex skips them until
  you do. Start a new Codex session, run /hooks and trust the Coding Agent Status
  Bar hooks."
add_hooks Codex codex "$CODEX_NEXT" "$CODEX_AGAIN"
if [ "${CODEX_HOME:-$HOME/.codex}" != "$HOME/.codex" ] &&
    grep -qs "status-bar-codex\.py" "$HOME/.codex/hooks.json"; then
    CODEX_HOME="$HOME/.codex" add_hooks Codex codex "$CODEX_NEXT" "$CODEX_AGAIN"
fi

step "Installing the Antigravity hooks"
add_hooks Antigravity antigravity "Antigravity: quit and reopen it, so it loads the hooks."

step "Installing the Cursor hooks"
add_hooks Cursor cursor "Cursor: nothing to do. Chats report their status from their next message."

opencode_found() {
    [ -d "/Applications/OpenCode.app" ] || [ -d "$HOME/Applications/OpenCode.app" ] ||
        command -v opencode >/dev/null 2>&1
}

if opencode_found || grep -qs "$MARKER" "$PLUGIN"; then
    step "Installing the OpenCode plugin"
    mkdir -p "$PLUGIN_DIR"
    if [ -e "$PLUGIN" ] && ! grep -q "$MARKER" "$PLUGIN"; then
        BACKUP="$PLUGIN.backup-$(date +%Y%m%d%H%M%S)"
        mv "$PLUGIN" "$BACKUP"
        warn "Moved an existing, unrelated $PLUGIN to $BACKUP."
    fi
    PLUGIN_URL="$("$PY" -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).as_uri())' \
        "$DATA_DIR/integrations/coding-agent-status-bar.js")"
    printf '// %s. Run its install.sh again to repair this.\nexport { default } from "%s";\n' \
        "$MARKER" "$PLUGIN_URL" >"$PLUGIN.tmp"
    mv "$PLUGIN.tmp" "$PLUGIN"
    echo "Installed $PLUGIN"
    if opencode_found; then
        next_step "OpenCode: quit it fully (Cmd+Q) and reopen it, so it loads the plugin."
    fi
fi

# A copy from before you set XDG_DATA_HOME. Nothing uses it anymore, unless hooks couldn't be moved.
OLD_DATA_DIR="$DEFAULT_DATA_HOME/coding-agent-status-bar"
if [ "$DATA_HOME" != "$DEFAULT_DATA_HOME" ] && [ -d "$OLD_DATA_DIR" ]; then
    if [ "$HOOKS_FAILED" = 0 ]; then
        rm -rf "$OLD_DATA_DIR"
    else
        warn "Kept $OLD_DATA_DIR, since some hooks may still run from there."
    fi
fi

if [ "$LAUNCH" = 1 ]; then
    open "$APP"
fi

printf '\nDone.'
if [ "${#NEXT[@]}" -gt 0 ]; then
    printf ' Next steps:\n'
    for line in "${NEXT[@]}"; do printf '\n  %s\n' "$line"; done
else
    printf '\n'
fi
cat <<EOF

If you install another of these agents later, run this to add it:
  "$DATA_DIR/install.sh"

If the icon is hidden behind the notch or other menu bar icons, hold Command
and drag it further right.
EOF
# Homebrew manages its own copy.
case "$REPO/" in
    "$(cd "$DATA_DIR" && pwd -P)/"|*/Cellar/*) ;;
    *)
        printf '\nNothing runs from this folder, so you can delete it:\n  %s\n' "$REPO"
        if [ "$RAN_FROM_PROJECT" = 1 ]; then
            echo "Your previous version did run from its project folder. Restart the agent sessions you"
            echo "have open before deleting that one."
        fi
        ;;
esac
