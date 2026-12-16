<img src="assets/AppIcon.png" width="128" alt="Coding Agent Status Bar icon">

# Coding Agent Status Bar

A small macOS menu bar item that shows what the [OpenCode](https://opencode.ai) desktop app,
and optionally Codex, Claude Code, Cursor and Antigravity, are doing.
Check it while you work in other apps to see whether your agents are still working, have finished,
or are waiting for you to approve something or answer a question.

This is a fork of [OpenClaudeAgent/opencode-monitor](https://github.com/OpenClaudeAgent/opencode-monitor)
(MIT licensed, now archived), first published as OpenCode Status Bar. It is a community project,
not an official OpenCode, OpenAI, Anthropic, Cursor or Google product.

## What You'll See

The menu bar shows an icon and a short status, combined across OpenCode,
[Codex](https://github.com/openai/codex) and [Claude Code](https://code.claude.com) (each in its
desktop app or a terminal session), the agent in [Cursor](https://cursor.com), and
[Antigravity](https://antigravity.google) (its app, IDE or CLI). The icon turns yellow only when
any of them needs you;
otherwise the icon and text follow your menu bar's light or dark appearance, like other menu bar
items.

| Status | Icon | Meaning |
|---|---|---|
| `Codex working`, `Cursor working`, ... | Terminal | One session is working, in the app named |
| `2 working`, `3 working`, ... | Terminal | Several sessions are working, added up across all apps |
| `Done` | Checkmark | A session finished within the last minute, and nothing is working |
| `Claude: approval`, `Codex: approval`, ... | Hand (yellow) | The app named is waiting for you to approve a request |
| `Claude: answer`, `Antigravity: answer`, ... | Question mark (yellow) | The app named asked you a question |
| `Claude needs attention`, ... | Exclamation mark (yellow) | The app named is waiting for both |
| `Needs attention` | Exclamation mark (yellow) | Several apps are waiting for you |
| `Agents idle` | Terminal | At least one app is running, with no recent activity |
| `Agents offline` | Terminal | None is running (OpenCode counts only once it has loaded the plugin) |

Approvals and questions come first, then working, then done, then idle. Counts are sessions (conversations), not sub-agents or open windows. Codex, Claude Code,
Cursor and Antigravity count as running while their desktop app is open, even if you only use the
Claude app for chat. Cursor can show working and done, but not approvals or questions, and
Antigravity can show questions but not approvals (see [Limitations](#limitations)).

Click the item for a dropdown with:

- **Show Claude**, **Show Codex**, **Show Antigravity**, **Show Cursor** and **Show OpenCode**, for
  the desktop apps you have installed. Each brings that app to the front, or opens it.
- A section per app listing each recent session and what it's waiting for. The Claude Code, Codex,
  Antigravity and Cursor sections appear while those apps run, and the OpenCode section while
  OpenCode is installed or running.
- **Refresh**, which checks every app again right away instead of at the next check 2 seconds later,
  **Settings…** and **Quit**.

### Clicking a Session

Clicking a session brings forward the app it runs in, whichever terminal, editor or desktop app that
is; hold the pointer over the session to see which. **It brings the app forward, not a particular
window or tab**, so with several windows open you may still have to pick the right one.

If the session doesn't run inside an app, such as under tmux or over ssh, clicking it opens the
agent's own desktop app instead. Without that either, the session is gray and can't be clicked.

### Settings

**Settings…** has a switch for each of these. Changes apply right away and are kept across restarts.

- **Launch at login** opens the app in the background when you log in.
- **Open when an agent starts** opens it when a session starts in any of the agents. It's on by
  default.
- **Sessions** and **Show button**, for each agent. Turning off an agent's sessions also leaves them
  out of the menu bar status and notifications. A Show button is on by default only while its app is
  installed; your own choice always wins.
- **Refresh button** shows or hides **Refresh** in the dropdown.
- **Notifications**, off by default: one switch for approvals and questions, one for finished
  sessions. Each request or finished turn is announced once, with the app's name and the project
  folder, never your prompts or any message. Clicking one does the same as clicking the session.
  macOS asks for your permission when you turn one on; if you say no, Settings tells you where to
  change that.

## Requirements

- macOS (tested on macOS 26 with an Apple silicon Mac)
- The OpenCode desktop app, version 2 (tested with 2.0). For OpenCode 1, see
  [Which Version to Install](#which-version-to-install).
- [uv](https://docs.astral.sh/uv/): `brew install uv`
- Xcode Command Line Tools: `xcode-select --install`

## Which Version to Install

OpenCode 2 changed how plugins work, so each major version of OpenCode needs its own version of
the plugin. The menu bar app itself is the same in both.

| Your OpenCode version | Install from         | Clone command                                                                      |
| --------------------- | -------------------- | ---------------------------------------------------------------------------------- |
| 2.x                   | `main`               | `git clone https://github.com/haoyangzhang99/CodingAgentStatusBar.git`                |
| 1.x                   | `opencode-v1` branch | `git clone -b opencode-v1 https://github.com/haoyangzhang99/CodingAgentStatusBar.git` |

To check your OpenCode version, select OpenCode in Finder's Applications folder and choose
File > Get Info, or run:

```sh
defaults read /Applications/OpenCode.app/Contents/Info.plist CFBundleShortVersionString
```

With the wrong version, OpenCode's sessions never appear: the menu bar stays on `Agents offline`
(or `Agents idle` while Codex, Claude Code, Cursor or Antigravity runs), and the dropdown shows
`No OpenCode instances`.

The `opencode-v1` branch is the last release that supports OpenCode 1, and new features are only
added to `main`.

### Moving from OpenCode 1 to OpenCode 2

After OpenCode updates to version 2, switch the project folder to `main`:

```sh
cd CodingAgentStatusBar
git fetch
git checkout main
git pull
./install.sh
```

Then fully quit OpenCode (Cmd+Q) and reopen it.

## Install

For OpenCode 2:

```sh
git clone https://github.com/haoyangzhang99/CodingAgentStatusBar.git
cd CodingAgentStatusBar
./install.sh
```

For OpenCode 1, use `git clone -b opencode-v1 ...` instead (see
[Which Version to Install](#which-version-to-install)).

The installer:

1. Installs Python 3.12 and the app's two dependencies in `.venv` inside this folder.
2. Builds `~/Applications/Coding Agent Status Bar.app` and checks that it starts correctly.
3. Adds the plugin `~/.config/opencode/plugins/coding-agent-status-bar.js`, which loads
   `integrations/coding-agent-status-bar.js` from this folder.
4. If Codex is installed, adds hooks to `~/.codex/hooks.json` that run
   `integrations/coding-agent-status-bar-codex.py` from this folder. Your other hooks are left as
   they are, and the original file is backed up once to `hooks.json.bak-coding-agent-status-bar`.
5. If Claude Code is installed, adds hooks to `~/.claude/settings.json` that run
   `integrations/coding-agent-status-bar-claude.py` from this folder. Your other hooks and
   settings are left as they are, and the original file is backed up once to
   `settings.json.bak-coding-agent-status-bar`.
6. If Cursor is installed, adds hooks to `~/.cursor/hooks.json` that run
   `integrations/coding-agent-status-bar-cursor.py` from this folder. Your other hooks are left as
   they are, and the original file is backed up once to `hooks.json.bak-coding-agent-status-bar`.
7. If Antigravity is installed, adds a hook named `coding-agent-status-bar` to
   `~/.gemini/config/hooks.json` that runs `integrations/coding-agent-status-bar-antigravity.py`
   from this folder. Your other hooks are left as they are, and the original file is backed up
   once to `hooks.json.bak-coding-agent-status-bar`.
8. Opens the app.

If you set `XDG_CONFIG_HOME`, `CODEX_HOME` or `CLAUDE_CONFIG_DIR`, the installer uses those folders
instead of `~/.config`, `~/.codex` and `~/.claude`, here and in the paths below. Run `./install.sh`
again after changing one, and run `./uninstall.sh` with the same values.

Then **fully quit OpenCode (Cmd+Q) and reopen it** so it loads the plugin. Until then the
dropdown shows `No OpenCode instances`. From then on, **OpenCode opens the status bar app whenever
it starts**, so you don't need to launch it yourself.

**For Codex, trust the new hooks once:** Codex skips new hooks until you review them. Start a
new Codex session, run `/hooks`, and trust the Coding Agent Status Bar hooks. Codex sessions that
were already open load hooks only when they start. After that, starting a Codex session also
opens the status bar app.

**Claude Code needs no extra step:** it picks up the new hooks on its own. Sessions that were
already open report their status from their next prompt. Starting a Claude Code session also
opens the status bar app.

**Cursor needs no extra step either:** it reloads `~/.cursor/hooks.json` on its own. Chats that
were already open report their status from their next message, and starting a new agent chat
opens the status bar app. Cloud agents run on another computer, so only chats running on this Mac
appear.

**For Antigravity, quit and reopen it once** so it loads the new hooks. After that, each
conversation reports its status from its next message, and starting a conversation opens the
status bar app. The hooks apply to the Antigravity app, its IDE and its CLI.

Keep the project folder where it is: the app, plugin, and hooks run from it. If you move the
folder, run `./install.sh` again, then trust the updated Codex hooks in `/hooks`.

To stop OpenCode, Codex, Claude Code, Cursor and Antigravity from opening the app, turn off **Open
when an agent starts** in Settings. That creates the file
`~/.config/coding-agent-status-bar/no-autolaunch`; if you made it yourself before, it still counts
and the switch shows as off.

## Update

```sh
git pull
./install.sh
```

**If you installed a version that showed subscription usage**, run `./install.sh` after pulling: it
removes the status line that version added to Claude Code, which brings back Claude Code's own
footer tips. A status line of your own is left as it is. The app no longer shows or reads usage.
For each other Claude Code profile, also run this here, with its folder:
`CLAUDE_CONFIG_DIR=~/.claude-b .venv/bin/python integrations/coding-agent-status-bar-claude.py install`

Restart OpenCode afterwards if the plugin changed. `git pull` stays on the version you
installed; to move from OpenCode 1 to 2, see
[Moving from OpenCode 1 to OpenCode 2](#moving-from-opencode-1-to-opencode-2).

### Coming From OpenCode Status Bar

This app used to be called OpenCode Status Bar, and the repository used to be
`haoyangzhang99/OpenCodeStatusBar`. GitHub redirects the old address, so `git pull` still works.
After pulling, run `./install.sh`: it removes the old app, plugin, and status files, replaces
the old Codex and Claude Code hooks, and keeps your `no-autolaunch` setting. Then restart
OpenCode, and in a new Codex session trust the renamed hooks in `/hooks`. Old logs stay in
`~/Library/Logs/OpenCodeStatusBar/` until you delete them or run `./uninstall.sh --purge`.

## Uninstall

```sh
./uninstall.sh          # removes the app, login item, plugin, hooks, and status files
./uninstall.sh --purge  # also removes logs and .venv
```

Then restart OpenCode to unload the plugin, and delete this folder if you no longer need it.

## How It Works

OpenCode's desktop app protects its local server with a password that changes every launch,
so outside programs can't query it directly. Instead, a small OpenCode plugin runs inside
OpenCode and every 2 seconds writes a status snapshot for each open project to
`~/.config/coding-agent-status-bar/bridge/`. The menu bar app reads those files and never
connects to OpenCode.

- Snapshots older than 15 seconds, or from an OpenCode process that has exited, are ignored.
- Finished sessions stay listed for 60 seconds, which is how `Done` appears. A new session is
  listed once it starts working.
- Approval and question states come from OpenCode's own request events (approvals are also
  checked against its pending list), not timing guesses.
- The plugin on `main` is written for OpenCode 2; OpenCode 1 users install the `opencode-v1`
  branch instead.
- When OpenCode starts, the plugin opens the menu bar app in the background (once per OpenCode
  launch). If you quit the app, it stays closed until OpenCode starts again.
- To find the app a session runs in, the status bar walks from the process its hook or plugin
  recorded up through the parent processes to the first one that has a Dock icon. A process ID that
  another process has taken over since then is recognized by its start time and ignored.
- For Codex, hooks run on each Codex event (prompt submitted, tool started or finished, approval
  requested, turn finished or interrupted, session started or ended) and write one status file
  per Codex session to `~/.config/coding-agent-status-bar/codex/`. Sessions of a Codex process that
  has exited are ignored.
- Claude Code works the same way, with status files in `~/.config/coding-agent-status-bar/claude/`.
  Its hooks also report failed turns, questions Claude asks you, and Claude Code's "idle for a
  minute" notification.
- Cursor works the same way, with status files in `~/.config/coding-agent-status-bar/cursor/`,
  from its agent hooks (message sent, tool finished, agent stopped, chat started or ended).
  Cursor also runs Claude Code's hooks for its own chats; the Claude Code hook ignores those, so
  a Cursor chat is never counted twice.
- Antigravity works the same way, with status files in
  `~/.config/coding-agent-status-bar/antigravity/`, from its agent hooks (conversation started,
  model call started, question asked or answered, agent stopped).
- Your Settings choices are kept in `~/.config/coding-agent-status-bar/settings.json`. **Launch at
  login** is the file
  `~/Library/LaunchAgents/io.github.haoyangzhang99.CodingAgentStatusBar.plist`.

Technical details are in [`integrations/README.md`](integrations/README.md).

## Privacy

- **Stays on your Mac.** The app makes no network requests.
- **Written by the plugin:** session IDs, titles, project folder paths, OpenCode's process ID, status
  flags, and when they changed. **Written by the Codex, Claude Code, Cursor and Antigravity hooks:**
  session IDs, project folder paths, the app's process ID, status flags, and when they changed.
  Files are readable only by your user account.
- **Not written:** prompts, messages, tool names, inputs or output, API keys, OpenCode's
  server password, or the email address and transcript path Cursor passes to its hooks, or the
  prompt, model and transcript path Antigravity passes to its hooks.
- **Logs** (`~/Library/Logs/CodingAgentStatusBar/`) get one line per status change, with counts
  only: no session titles or paths.

## Limitations

- macOS only. Made for the OpenCode desktop app; the terminal version of OpenCode is untested.
- The plugin reads approvals and questions through an internal part of OpenCode's plugin client,
  so a future OpenCode update could break those two indicators.
- Codex sends no event when a turn fails with an error, so a failed Codex turn shows as working
  until its next event, or for at most 15 minutes. Waiting for approval has no time limit.
- Codex hook events don't identify individual approval requests, so if Codex runs tools in
  parallel, finishing one tool can hide another tool's pending approval. Claude Code has the
  same limit when a parallel tool finishes, though a tool merely starting doesn't hide it.
- Claude Code sends no event when you press Esc, so an interrupted Claude Code turn shows as
  working (or waiting) for about a minute, until its idle notification arrives.
- Cursor sends no event while it waits for you to approve a command or answer a question, so a
  Cursor chat shows as working then.
- Cursor chats are titled by their project folder, since Cursor doesn't pass chat titles to hooks.
- Antigravity sends no event while it waits for you to approve a command, so a conversation
  shows as working then; its questions (`ask_question`) do show. It sends no event when a
  conversation ends, so a finished one shows as `Done` for a minute, like the others. A long tool
  call with no model calls around it counts as idle after 15 minutes. Conversations are titled by
  their project folder.
- Clicking a session can't choose a window or tab, only the app. A terminal that keeps sessions alive
  in a background process of its own counts as no app once that process no longer belongs to it, for
  example after you restart the terminal.
- Since Cursor and Antigravity don't report every wait, notifications can't either.
- On a crowded menu bar, macOS may hide the item behind the notch. Hold Command and drag it
  further right.
- The app links against the Python that `install.sh` set up. If you delete uv's Python
  installations, run `./install.sh` again.

## Development

```sh
uv sync                                  # includes test dependencies
uv run pytest tests/ -q                  # Python tests
make test                                # Python and plugin tests
```

After changing Python code, quit the app from its menu and reopen it. After changing the plugin,
restart OpenCode.

See [DEVELOPMENT.md](DEVELOPMENT.md) for the project layout, running from source, and debugging.

The original project's dashboard, analytics database, security scanner, local API server, and
Claude usage tracking were removed in this fork. They remain available in the
[original repository](https://github.com/OpenClaudeAgent/opencode-monitor) and in this
repository's Git history.

## Credits and License

Based on [opencode-monitor](https://github.com/OpenClaudeAgent/opencode-monitor) by OpenClaudeAgent.
MIT License; see [LICENSE](LICENSE).
