# Development Guide

For installing and using the app, see [README.md](README.md). This guide is for changing it.

## Setup

```sh
uv sync                     # app and test dependencies in .venv
```

## Run From Source

Quit the installed app first (click it, then **Quit**), so two copies don't compete for the menu bar.

```sh
make run                    # run the menu bar app from this folder
make run-debug              # same, with debug logs printed to the terminal
```

To test your changes as the installed app instead, run `./install.sh` again. Launch at login and
notifications only work there: from source, their switches are disabled.

## Project Layout

The whole app is these parts:

| Path | Purpose |
|---|---|
| `integrations/coding-agent-status-bar.js` | OpenCode plugin that writes status snapshots |
| `integrations/coding-agent-status-bar-codex.py` | Codex hooks that write status files; installs and removes the hooks |
| `integrations/coding-agent-status-bar-claude.py` | The same for Claude Code |
| `integrations/coding-agent-status-bar-cursor.py` | The same for Cursor |
| `integrations/coding-agent-status-bar-antigravity.py` | The same for Antigravity |
| `integrations/launcher.m` | Native app executable that embeds Python |
| `src/coding_agent_status_bar/core/monitor/bridge.py` | Reads snapshots into app state |
| `src/coding_agent_status_bar/core/monitor/hooks.py` | Reads Codex, Claude Code, Cursor and Antigravity status files into app state |
| `src/coding_agent_status_bar/core/apps.py` | The agents in the order they're listed, and which desktop apps are installed |
| `src/coding_agent_status_bar/core/processes.py` | Finds the app a session runs in, for clicking it |
| `src/coding_agent_status_bar/core/events.py` | What to notify about, once per request or finished turn |
| `src/coding_agent_status_bar/core/settings.py` | What you chose in Settings, and saving that |
| `src/coding_agent_status_bar/core/login_item.py` | Launch at login |
| `src/coding_agent_status_bar/core/paths.py` | The folder shared with the plugin and the hooks |
| `src/coding_agent_status_bar/core/models.py` | Session, tool, and state data classes |
| `src/coding_agent_status_bar/app/` | Menu bar app: status label, icons, dropdown, polling loop |
| `src/coding_agent_status_bar/ui/menu.py` | Builds the dropdown's session rows |
| `src/coding_agent_status_bar/ui/settings.py` | The Settings window and its switches |
| `src/coding_agent_status_bar/ui/notifications.py` | Sends macOS notifications and knows whether they're allowed |
| `src/coding_agent_status_bar/utils/logger.py` | Logging |
| `tools/pycode/` | Code navigation and quality CLI for development (see `.opencode/AGENTS.md`) |
| `install.sh`, `uninstall.sh` | Build, install, and remove the app and plugin |
| `assets/make_icon.py` | Draws the app icon; run `uv run python assets/make_icon.py` to regenerate `AppIcon.png` and `AppIcon.icns` |

How the plugin, snapshots, and launcher fit together is described in
[integrations/README.md](integrations/README.md).

### Removed From the Original Project

The original [opencode-monitor](https://github.com/OpenClaudeAgent/opencode-monitor) also had a
dashboard, analytics database, security scanner, local API server, Claude usage tracking, and
port-scanning discovery for older OpenCode versions. This fork removed them; they remain in the
original repository and in this repository's Git history.

## Tests

```sh
make test                   # Python tests (about 740) and plugin tests
make lint                   # ruff (including integrations/) and shellcheck
```

Python tests run in parallel and in random order by default.

## Debugging

| File | Contents |
|---|---|
| `~/Library/Logs/CodingAgentStatusBar/coding-agent-status-bar.log` | Startup, each status change, errors |
| `~/Library/Logs/CodingAgentStatusBar/launcher.log` | Python startup errors from the native launcher; past 1 MB it moves to `launcher.log.1` at the next start |
| `~/.config/coding-agent-status-bar/bridge/*.json` | Live snapshots written by the plugin |
| `~/.config/coding-agent-status-bar/codex/*.json` | Codex session status written by the hooks |
| `~/.config/coding-agent-status-bar/claude/*.json` | Claude Code session status written by the hooks |
| `~/.config/coding-agent-status-bar/cursor/*.json` | Cursor chat status written by the hooks |
| `~/.config/coding-agent-status-bar/antigravity/*.json` | Antigravity conversation status written by the hooks |
| `~/.config/coding-agent-status-bar/settings.json` | Your choices in Settings; what's missing has its default |
| `~/.config/coding-agent-status-bar/no-autolaunch` | Exists while **Open when an agent starts** is off |
| `~/Library/LaunchAgents/io.github.haoyangzhang99.CodingAgentStatusBar.plist` | Exists while **Launch at login** is on |

If `XDG_CONFIG_HOME` was set when you ran `./install.sh`, the files above are in that folder instead
of `~/.config`. `CODEX_HOME` and `CLAUDE_CONFIG_DIR` likewise replace `~/.codex` and `~/.claude` below.

**No Codex status:**
- Check that `~/.codex/hooks.json` has hooks running `coding-agent-status-bar-codex.py`; if not, run
  `./install.sh` again.
- In a new Codex session, run `/hooks`: Codex skips hooks you haven't trusted, and asks again
  after their command changes.
- Check for status files: `ls -l ~/.config/coding-agent-status-bar/codex/`. One is rewritten on
  every Codex event.

**No Claude Code status:**
- Check that `~/.claude/settings.json` has hooks running `coding-agent-status-bar-claude.py`; if not,
  run `./install.sh` again. In Claude Code, `/hooks` lists the hooks it has loaded.
- Check for status files: `ls -l ~/.config/coding-agent-status-bar/claude/`. One is rewritten on
  every Claude Code event.

**No Cursor status:**
- Check that `~/.cursor/hooks.json` has hooks running `coding-agent-status-bar-cursor.py`; if not,
  run `./install.sh` again. Cursor's **Hooks** settings tab and **Hooks** output channel show
  whether they loaded and ran.
- Check for status files: `ls -l ~/.config/coding-agent-status-bar/cursor/`. One is rewritten
  when you send a message, after each tool, and when the agent stops.

**No Antigravity status:**
- Check that `~/.gemini/config/hooks.json` has a `coding-agent-status-bar` hook running
  `coding-agent-status-bar-antigravity.py`; if not, run `./install.sh` again, then quit and reopen
  Antigravity. In its CLI, `/hooks` lists the hooks it has loaded; in the app, **…** >
  **Customizations** > **Hooks**.
- Check for status files: `ls -l ~/.config/coding-agent-status-bar/antigravity/`. One is rewritten
  before each model call and when the agent stops.

**Dropdown shows `No OpenCode instances`** (menu bar on `Agents offline` without Codex or
Claude Code), which it does only while the OpenCode app is installed:
- Check for fresh snapshots: `ls -l ~/.config/coding-agent-status-bar/bridge/`. Files are rewritten
  every 2 seconds while OpenCode runs.
- If there are none, OpenCode hasn't loaded the plugin. Check that
  `~/.config/opencode/plugins/coding-agent-status-bar.js` exists, then quit OpenCode with Cmd+Q and reopen it.

**App doesn't appear in the menu bar:**
- Check it's running: `pgrep -fl CodingAgentStatusBar`
- Check `launcher.log` for Python errors, and run the self-check:
  `"$HOME/Applications/Coding Agent Status Bar.app/Contents/MacOS/CodingAgentStatusBar" --check`
- The item may be hidden behind the notch; hold Command and drag it further right.

## Making Changes

- After changing Python code, restart the app. After changing the plugin, restart OpenCode.
  Changes to the Codex hook script apply on the next Codex event; changes to the hook commands
  need `./install.sh` and trusting them again in Codex's `/hooks`. The Claude Code, Cursor and
  Antigravity hook scripts work the same way, without the trust step.
- Keep the app free of network access and the plugin free of prompts, messages, tool arguments,
  and credentials. `README.md`'s Privacy section documents those promises.
- Update the snapshot format in `integrations/README.md` if you change it, and keep the plugin
  and `bridge.py` compatible, since users may update one before restarting the other.
