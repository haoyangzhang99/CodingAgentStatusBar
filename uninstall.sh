#!/bin/bash
# Remove Coding Agent Status Bar: the app, its files in ~/.local/share/coding-agent-status-bar, its
# login item, its Claude Code, Codex, Antigravity and Cursor hooks, its OpenCode plugin and status
# files. Works from the project folder and from the installed copy.
set -euo pipefail

APP_NAME="Coding Agent Status Bar"
EXEC_NAME="CodingAgentStatusBar"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
APP="$HOME/Applications/$APP_NAME.app"
# The same rule as the app, plugin and hook scripts: $XDG_CONFIG_HOME if it's an absolute path.
DEFAULT_CONFIG_HOME="$HOME/.config"
case "${XDG_CONFIG_HOME:-}" in
    /*) CONFIG_HOME="${XDG_CONFIG_HOME%/}" ;;
    *) CONFIG_HOME="$DEFAULT_CONFIG_HOME" ;;
esac
MARKER="Installed by Coding Agent Status Bar"
# Before XDG_CONFIG_HOME was read, everything went to ~/.config, so clean up both.
CONFIG_HOMES=("$CONFIG_HOME")
[ "$CONFIG_HOME" = "$DEFAULT_CONFIG_HOME" ] || CONFIG_HOMES+=("$DEFAULT_CONFIG_HOME")
# The same for $XDG_DATA_HOME, where the app's own files are.
DEFAULT_DATA_HOME="$HOME/.local/share"
case "${XDG_DATA_HOME:-}" in
    /*) DATA_HOME="${XDG_DATA_HOME%/}" ;;
    *) DATA_HOME="$DEFAULT_DATA_HOME" ;;
esac
DATA_HOMES=("$DATA_HOME")
[ "$DATA_HOME" = "$DEFAULT_DATA_HOME" ] || DATA_HOMES+=("$DEFAULT_DATA_HOME")
LOG_DIR="$HOME/Library/Logs/CodingAgentStatusBar"
LOGIN_ITEM="$HOME/Library/LaunchAgents/io.github.haoyangzhang99.CodingAgentStatusBar.plist"
PURGE=0
PLUGIN_REMOVED=0

usage() {
    cat <<EOF
Usage: uninstall.sh [--purge]

Removes "$APP_NAME.app", its files in ~/.local/share/coding-agent-status-bar,
its login item, the Claude Code, Codex, Antigravity and Cursor hooks, the OpenCode
plugin, and status files. Your settings and the logs stay.

  --purge   Also delete your settings and the logs.
EOF
}

for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

# Wait for it to quit, so it can't write its logs or settings again after they're removed.
for pid in $(pgrep -f "/Contents/MacOS/$EXEC_NAME" 2>/dev/null || true); do
    case "$(ps -o command= -p "$pid" 2>/dev/null)" in
        "$APP/Contents/MacOS/$EXEC_NAME"*)
            kill "$pid" 2>/dev/null || true
            for _ in 1 2 3 4 5 6 7 8 9 10; do
                kill -0 "$pid" 2>/dev/null || break
                sleep 0.5
            done
            ;;
    esac
done

if [ -d "$APP" ]; then
    rm -rf "$APP"
    echo "Removed $APP"
fi
# Left by an install that was stopped at once.
rm -rf "$HOME/Applications/.$EXEC_NAME-previous-".*.app

# Launch at login, if you turned it on in Settings.
if [ -e "$LOGIN_ITEM" ]; then
    rm -f "$LOGIN_ITEM"
    echo "Removed $LOGIN_ITEM"
fi

# The menu bar library makes this folder and leaves it empty.
rmdir "$HOME/Library/Application Support/$APP_NAME" 2>/dev/null || true

for config_home in "${CONFIG_HOMES[@]}"; do
    PLUGIN="$config_home/opencode/plugins/coding-agent-status-bar.js"
    if [ -e "$PLUGIN" ]; then
        if grep -q "$MARKER" "$PLUGIN"; then
            rm -f "$PLUGIN"
            PLUGIN_REMOVED=1
            echo "Removed $PLUGIN"
        else
            echo "Left $PLUGIN in place: it was not created by install.sh." >&2
        fi
    fi
done

PY=python3
for folder in "$REPO" "$DEFAULT_DATA_HOME/coding-agent-status-bar" "$DATA_HOME/coding-agent-status-bar"; do
    if [ -x "$folder/.venv/bin/python" ]; then PY="$folder/.venv/bin/python"; fi
done
# Usage: remove_hooks <name> <script> <file they're in>
remove_hooks() {
    "$PY" "$REPO/integrations/coding-agent-status-bar-$2.py" uninstall ||
        echo "Could not remove the $1 hooks from $3; remove them yourself." >&2
}
remove_hooks "Claude Code" claude "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json"
# Other profiles, such as ~/.claude-work.
for file in "$HOME"/.claude*/settings.json; do
    if grep -qs "status-bar-claude\.py" "$file"; then
        CLAUDE_CONFIG_DIR="$(dirname "$file")" remove_hooks "Claude Code" claude "$file"
    fi
done
remove_hooks Codex codex "${CODEX_HOME:-$HOME/.codex}/hooks.json"
remove_hooks Antigravity antigravity "$HOME/.gemini/config/hooks.json"
remove_hooks Cursor cursor "$HOME/.cursor/hooks.json"

# The last two are from versions that showed subscription usage.
for config_home in "${CONFIG_HOMES[@]}"; do
    for name in bridge codex claude cursor antigravity claude-usage.json dismissed-reminders.json; do
        rm -rf "$config_home/coding-agent-status-bar/$name"
    done
done

if [ "$PURGE" = 1 ]; then
    for config_home in "${CONFIG_HOMES[@]}"; do
        rm -rf "$config_home/coding-agent-status-bar"
    done
    # The second one is from before the app was renamed from OpenCode Status Bar.
    rm -rf "$LOG_DIR" "$HOME/Library/Logs/OpenCodeStatusBar"
    echo "Removed your settings and the logs"
fi

# Last, since this script may be in there.
for data_home in "${DATA_HOMES[@]}"; do
    # The hidden ones are left by an install that was killed.
    for folder in "$data_home/coding-agent-status-bar" "$data_home"/.coding-agent-status-bar.??????; do
        if [ -d "$folder" ]; then
            rm -rf "$folder"
            echo "Removed $folder"
        fi
    done
done

printf '\nDone.\n'
if [ "$PLUGIN_REMOVED" = 1 ]; then
    echo "Quit and reopen OpenCode to unload the plugin; until then it keeps writing status files."
fi
case "$REPO" in
    */Cellar/*) echo "To remove the Homebrew package too, run: brew uninstall coding-agent-status-bar" ;;
esac
