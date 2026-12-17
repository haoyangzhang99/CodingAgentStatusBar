# Changelog

## 1.0.0

The first release.

- Shows in the menu bar whether Claude Code, Codex and Antigravity are working, done, or waiting for
  you, with Cursor and OpenCode as optional extras. One agent that needs you is named, such as
  `Claude: approval`.
- Lists each session in a dropdown. Clicking one brings forward the app it runs in.
- Can send macOS notifications, off by default: one switch for approvals and questions, one for
  finished sessions. Clicking one brings forward the app the session runs in.
- Keeps a Claude Code or Codex session shown as working while a long command runs, for up to 3 hours.
- Keeps a Claude Code session shown as working while a background command or sub-agent runs after
  the turn ends, for up to 3 hours. Done, and its notification, come when the last one ends.
- Has a Settings window to choose which agents to show, to launch the app at login, and to open it
  when an agent starts.
- Runs from its own folder, `~/.local/share/coding-agent-status-bar`, so you can delete the folder you
  installed it from. An update that fails leaves the previous version working.
- Adds the OpenCode plugin only if you have OpenCode.

### If you used it before 1.0

- Run `./install.sh` once more from the updated project folder. It moves the app and the hooks to their
  new place and keeps your settings. You can then restart your open agent sessions and delete the
  project folder.
- Codex asks you to trust the hooks again, once, since their commands changed: run `/hooks` in a new
  Codex session.
- Claude Code profiles in `~/.claude*` folders that already have the hooks are moved along. For one
  anywhere else, run the command in [More Than One Claude Code Profile](README.md#more-than-one-claude-code-profile).
- Subscription usage and its reminders are gone, and so is the status line they needed in Claude Code.
