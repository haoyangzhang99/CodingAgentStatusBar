#!/bin/bash
# Remove Coding Agent Status Bar's app, login item, plugin, Codex, Claude Code, Cursor and
# Antigravity hooks, and status files.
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
CONFIG_DIR="$CONFIG_HOME/coding-agent-status-bar"
# Before XDG_CONFIG_HOME was read, everything went to ~/.config, so clean up both.
CONFIG_HOMES=("$CONFIG_HOME")
[ "$CONFIG_HOME" = "$DEFAULT_CONFIG_HOME" ] || CONFIG_HOMES+=("$DEFAULT_CONFIG_HOME")
LOG_DIR="$HOME/Library/Logs/CodingAgentStatusBar"
LOGIN_ITEM="$HOME/Library/LaunchAgents/io.github.haoyangzhang99.CodingAgentStatusBar.plist"
PURGE=0

usage() {
    cat <<EOF
Usage: ./uninstall.sh [--purge]

Removes "$APP_NAME.app", its login item, the OpenCode plugin, the Codex, Claude Code,
Cursor and Antigravity hooks, and live status files.

  --purge   Also delete logs and this folder's .venv.
EOF
}

for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

for pid in $(pgrep -f "/Contents/MacOS/$EXEC_NAME" 2>/dev/null || true); do
    case "$(ps -o command= -p "$pid" 2>/dev/null)" in
        "$APP/Contents/MacOS/$EXEC_NAME"*) kill "$pid" 2>/dev/null || true ;;
    esac
done

if [ -d "$APP" ]; then
    rm -rf "$APP"
    echo "Removed $APP"
fi

# Launch at login, if you turned it on in Settings.
if [ -e "$LOGIN_ITEM" ]; then
    rm -f "$LOGIN_ITEM"
    echo "Removed $LOGIN_ITEM"
fi

for config_home in "${CONFIG_HOMES[@]}"; do
    PLUGIN="$config_home/opencode/plugins/coding-agent-status-bar.js"
    if [ -e "$PLUGIN" ]; then
        if grep -q "$MARKER" "$PLUGIN"; then
            rm -f "$PLUGIN"
            echo "Removed $PLUGIN"
        else
            echo "Left $PLUGIN in place: it was not created by install.sh." >&2
        fi
    fi
done

PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || PY=python3
"$PY" "$REPO/integrations/coding-agent-status-bar-codex.py" uninstall ||
    echo "Could not remove the Codex hooks from ${CODEX_HOME:-~/.codex}/hooks.json; remove them yourself." >&2
"$PY" "$REPO/integrations/coding-agent-status-bar-claude.py" uninstall ||
    echo "Could not remove the Claude Code hooks from ${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json; remove them yourself." >&2
"$PY" "$REPO/integrations/coding-agent-status-bar-cursor.py" uninstall ||
    echo "Could not remove the Cursor hooks from ~/.cursor/hooks.json; remove them yourself." >&2
"$PY" "$REPO/integrations/coding-agent-status-bar-antigravity.py" uninstall ||
    echo "Could not remove the Antigravity hooks from ~/.gemini/config/hooks.json; remove them yourself." >&2

# The last two are from versions that showed subscription usage.
for config_home in "${CONFIG_HOMES[@]}"; do
    for name in bridge codex claude cursor antigravity claude-usage.json dismissed-reminders.json; do
        rm -rf "$config_home/coding-agent-status-bar/$name"
    done
done

if [ "$PURGE" = 1 ]; then
    # Logs from before the app was renamed from OpenCode Status Bar.
    for config_home in "${CONFIG_HOMES[@]}"; do
        rm -rf "$config_home/coding-agent-status-bar"
    done
    rm -rf "$LOG_DIR" "$HOME/Library/Logs/OpenCodeStatusBar" "$REPO/.venv"
    echo "Removed logs and $REPO/.venv"
fi

cat <<EOF

Done. Quit and reopen OpenCode to unload the plugin; until then it keeps
writing status files to $CONFIG_DIR/bridge.
This project folder was left in place; delete it yourself if you no longer need it.
EOF
