<img src="assets/AppIcon.png" width="96" alt="">

# Coding Agent Status Bar

See in the macOS menu bar whether **Claude Code**, **Codex** and **Antigravity** are working, done, or
waiting for you, while you do something else. **Cursor** and **OpenCode** work too, if you use them.

<p>
  <img src="docs/images/menu-light.png" width="300" alt="Light mode: the menu bar says “Claude: approval”. The dropdown lists the sessions weather-app, which needs approval, recipe-blog, budget-tracker and trail-maps under Claude Code, Codex and Antigravity.">
  <img src="docs/images/menu-dark.png" width="300" alt="The same in dark mode.">
</p>

- **One status for all of them.** The icon turns yellow only when an agent needs you.
- **Click a session** to bring forward the terminal, editor or desktop app it runs in.
- **Private.** It makes no network requests and never stores your prompts or code.
  See [Privacy](#privacy).

| In the menu bar | Meaning |
|---|---|
| `Claude: approval` | Claude Code is waiting for you to approve something (yellow) |
| `Codex working`, `3 working` | One session is working, or several |
| `Claude: answer` | Claude Code asked you a question (yellow) |
| `Needs attention` | Several agents are waiting for you (yellow) |
| `Done` | A session finished within the last minute, and nothing is working |
| `Agents idle`, `Agents offline` | Nothing happened recently, or no agent is running |

## Install

You need macOS 12 or later (tested on macOS 26 and 27 with Apple silicon) and the Xcode Command Line
Tools (`xcode-select --install`).

**With [Homebrew](https://brew.sh)**:

```sh
brew install haoyangzhang99/tap/coding-agent-status-bar
coding-agent-status-bar-install
```

**From source**, which also needs [uv](https://docs.astral.sh/uv/) (`brew install uv`):

```sh
git clone https://github.com/haoyangzhang99/CodingAgentStatusBar.git
cd CodingAgentStatusBar
./install.sh
```

You can delete the `CodingAgentStatusBar` folder afterwards.

Then, for each agent you use:

| Agent | What to do once |
|---|---|
| Claude Code | Nothing |
| Codex | Start a new session, run `/hooks`, and **trust** the Coding Agent Status Bar hooks. Codex skips them until you do. |
| Antigravity | Quit and reopen it |
| Cursor | Nothing |
| OpenCode (version 2) | Quit it with Cmd+Q and reopen it |

From then on, the app opens by itself when an agent starts.

Agents you don't have are skipped. If you install one later, [run the installer again](#update) to add it.

### What the Installer Changes

- It builds `~/Applications/Coding Agent Status Bar.app`, and keeps the files it runs from in
  `~/.local/share/coding-agent-status-bar`. uv downloads Python and two small libraries for it.
- It adds hooks, commands that an agent runs when something happens, to `~/.claude/settings.json`,
  `~/.codex/hooks.json`, `~/.gemini/config/hooks.json` (Antigravity) and `~/.cursor/hooks.json`. Your
  own hooks and settings stay, and the original file is kept next to it, ending in
  `.bak-coding-agent-status-bar`.
- For OpenCode it adds a plugin, `~/.config/opencode/plugins/coding-agent-status-bar.js`.

It follows `XDG_DATA_HOME`, `XDG_CONFIG_HOME`, `CLAUDE_CONFIG_DIR` and `CODEX_HOME` if you set them. Use
the same values when you update or uninstall.

### More Than One Claude Code Profile

If you use another profile through `CLAUDE_CONFIG_DIR`, add the hooks there too, with its folder:

```sh
cd ~/.local/share/coding-agent-status-bar
CLAUDE_CONFIG_DIR=~/.claude-work .venv/bin/python integrations/coding-agent-status-bar-claude.py install
```

You need this once. Updating and uninstalling then include every `~/.claude*` folder that has the hooks.
For a folder anywhere else, run it again with `uninstall` at the end to remove them.

## Privacy

Everything stays on your Mac. The app, the hooks and the plugin make no network requests.

**What it keeps**, in files that only your user account can read: for each session an ID, the project
folder, a process ID, whether it's working, done or waiting for you, and when that changed. For OpenCode also the
session's title.

**What it never keeps:** prompts, messages, code, tool names, input or output, API keys, or email
addresses. Agents pass some of these to every hook; the hooks ignore them. The app never opens the
agents' own session files.

The files are in `~/.config/coding-agent-status-bar`. The log in `~/Library/Logs/CodingAgentStatusBar`
records status changes as counts, without titles or folders.

## Settings

Click the menu bar item, then **Settings…**:

- **Launch at login**
- **Open when an agent starts**, on by default
- **Sessions** and **Show button**, for each agent. Turning off an agent's sessions also leaves them out
  of the menu bar and notifications.
- **Refresh button**
- **Notifications**, off by default: one switch for approvals and questions, one for finished sessions.

### Notifications

Each request or finished turn is announced once, with the agent's name and the project folder, never your
prompts or any message. Clicking one does the same as clicking the session. macOS asks for permission when
you turn a switch on; if you say no, Settings tells you where to change that. Cursor and Antigravity don't
report every wait (see [Troubleshooting](#troubleshooting)), so they can't notify about those either.

## Update

With Homebrew:

```sh
brew upgrade coding-agent-status-bar
coding-agent-status-bar-install
```

From source, run `git pull` and `./install.sh` in the project folder, or clone it again if you deleted it.

To repair the app, or to add an agent you installed later, run
`~/.local/share/coding-agent-status-bar/install.sh`.

Your settings stay, and a failed update leaves the version you had.

**Coming from a version before 1.0?** It ran from the project folder. `./install.sh` moves everything out
of there. Afterwards, trust the hooks again in Codex with `/hooks`, and restart your open agent sessions
before you delete the folder.

## Uninstall

```sh
~/.local/share/coding-agent-status-bar/uninstall.sh
```

This removes the app, its hooks, its plugin and its files. Add `--purge` to also delete your settings and
the logs. With Homebrew, run `coding-agent-status-bar-uninstall` and then
`brew uninstall coding-agent-status-bar`.

Copies of your original settings files (`*.bak-coding-agent-status-bar`) and uv's downloads stay.

## Troubleshooting

**The app doesn't appear.** It may be hidden behind the notch: hold Command and drag other items away, or
quit one. Otherwise look in `~/Library/Logs/CodingAgentStatusBar/launcher.log`, and run the installer
again. That also helps if you removed uv's Python.

**An agent's sessions don't appear.**
- Sessions that were open before you installed may report only after their next message, or after a restart.
- Codex: run `/hooks` in a new session and check that the hooks are trusted.
- Claude Code: `/hooks` should list `coding-agent-status-bar-claude.py`. If you use `CLAUDE_CONFIG_DIR`,
  see [More Than One Claude Code Profile](#more-than-one-claude-code-profile).
- Antigravity and OpenCode: quit and reopen them.
- Check that the agent's **Sessions** switch is on in Settings.

**A status looks wrong.** Some agents don't report everything:

| Agent | What it can't show |
|---|---|
| Claude Code | After you press Esc, a session shows as working for up to a minute. A background command or sub-agent shows as working for at most 3 hours after the turn ends |
| Codex | A turn that fails shows as working until the next event, for at most 15 minutes (3 hours if a tool was running). Background terminals don't keep a session working |
| Antigravity | Waiting for an approval shows as working; questions do show. During a tool call running over 15 minutes, the session leaves the menu |
| Cursor | Waiting for an approval or an answer shows as working. During a tool call running over 15 minutes, the session leaves the menu |
| OpenCode | Only version 2 works; its terminal version is untested |

If Claude Code or Codex runs several tools at once, one finishing can hide another's pending approval.

**Clicking a session opens the wrong window.** It brings the app forward, not a particular window or tab.
Under tmux or ssh it opens the agent's desktop app instead, and without one the session can't be clicked.

More ways to debug are in [DEVELOPMENT.md](DEVELOPMENT.md#debugging).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md) for security problems.
[integrations/README.md](integrations/README.md) explains how each agent is connected.

## Credits and License

Based on [opencode-monitor](https://github.com/OpenClaudeAgent/opencode-monitor) by OpenClaudeAgent. This is
a community project, not an official product of Anthropic, OpenAI, Google, Cursor or OpenCode.

MIT License; see [LICENSE](LICENSE).
