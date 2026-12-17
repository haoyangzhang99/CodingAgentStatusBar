# Integration Details

Claude Code, Codex, Antigravity and Cursor report their status through hooks, and OpenCode through a
plugin. `install.sh` copies these and the app to `~/.local/share/coding-agent-status-bar` (`<data>` below)
and sets them up for the agents you have.

## Installing

`install.sh` builds the new version, with its own Python environment, in a hidden folder next to `<data>`
and checks that it starts. Only then does it trade places with the installed copy, in one step
(`renamex_np` with `RENAME_SWAP`), so a hook that runs at that moment always finds its script. If
anything fails up to the point where the new app is in place and starts, the previous copy and app are
put back. What's put back follows from what's on disk, so this also works when the installer is stopped
between two steps. If some hooks can't be moved to a new `XDG_DATA_HOME`, the old copy stays. Since the paths stay the same, hook commands don't change from one version to the next, and
Codex keeps trusting them.

Claude Code hooks are also updated and removed in every other `~/.claude*` folder that has them.

## Folders

Every part finds its files the same way, so they always agree:

- `$XDG_CONFIG_HOME` replaces `~/.config` (for status files, settings, `no-autolaunch` and the
  OpenCode plugin) if it's an absolute path.
- `$XDG_DATA_HOME` replaces `~/.local/share` (for the installed copy) if it's an absolute path.
- `$CODEX_HOME` replaces `~/.codex`, and `$CLAUDE_CONFIG_DIR` replaces `~/.claude`, when adding and
  removing hooks.

Apps opened from the Dock or Finder don't get your shell's variables. So if `XDG_CONFIG_HOME` is set
when `install.sh` runs, it's compiled into the launcher, and each hook command starts with
`XDG_CONFIG_HOME=<folder>`. OpenCode itself finds its plugins through the variable, so the plugin
just reads it. Earlier versions always used the default folders: `install.sh` moves your settings
from there, and uninstalling cleans up both places. The paths below are the defaults.

## Status Plugin (`coding-agent-status-bar.js`)

OpenCode Desktop's local server requires a password generated at each launch, so outside
programs can't discover or query it. This plugin runs inside OpenCode and uses the context
OpenCode gives every plugin. It is an OpenCode 2 plugin (a default export with `id` and
`setup(ctx)`); OpenCode 1 can't load it.

The V2 plugin context can't list sessions, their status or pending questions, so for each open
project directory the plugin follows OpenCode's event stream (`ctx.event.subscribe`):

- execution started/succeeded/failed/interrupted, step started, retry scheduled and status
  events give each session's status (`busy`, `retry`, `idle`);
- `permission.asked`/`permission.replied` and `form.created`/`form.replied`/`form.cancelled`
  track pending permission requests and questions. A finished run clears both, and every 2
  seconds flagged sessions are checked against `ctx.permission.list`;
- sessions are matched to the directory from the event's location or, when an event has none,
  one `ctx.session.get` lookup, which also supplies the title and `parentID`.

Every 2 seconds it writes `~/.config/coding-agent-status-bar/bridge/<pid>-<sha256(directory)>.json`
atomically, with file mode `0600` in a `0700` directory. Idle sessions stay listed for 60 seconds
after their last event. A session isn't listed until it runs, asks for something or finishes
a run, so a new empty chat, or an old one you rename, doesn't show as `Done`.

Snapshot format:

```json
{"version": 1, "pid": 1234, "updated": 1790000000000, "directory": "/path/to/project",
 "sessions": [{"id": "ses_...", "title": "...", "directory": "/path/to/project",
               "parentID": "ses_...", "status": "busy", "tools": [],
               "question": false, "permission": true, "asked": 1790000000000}]}
```

`parentID` appears only for sub-agent sessions. `asked` is when a waiting session made its latest
request, and `finished`, for an idle one, when its last run ended; the app notifies you once for
each. `tools` is always empty: tool names and arguments are never exported.

Behavior details:

- Snapshot writes never overlap.
- While the event stream is down the snapshot's timestamp isn't refreshed, so the app treats
  stale data as offline. The plugin resubscribes every second until the stream is back.
- When OpenCode unloads the plugin for a project, the cleanup function returned by `setup` stops
  the stream and deletes its snapshot.
- Plugin startup never fails because the snapshot folder is unavailable.
- A session that was already running when the plugin loaded appears at its next step.
- The plugin remembers up to 500 sessions that were deleted or belong to other directories, so it
  doesn't look them up on every event.

### Opening the App

When OpenCode loads the plugin, it runs `open -g -b io.github.haoyangzhang99.CodingAgentStatusBar`,
which starts the menu bar app in the background, or does nothing if it's already running. OpenCode
loads the plugin once per project, so a flag on `globalThis` limits this to the first load in each
OpenCode process. If macOS doesn't know the app's ID yet, the plugin opens
`~/Applications/Coding Agent Status Bar.app` directly. Failures are ignored.

While `~/.config/coding-agent-status-bar/no-autolaunch` exists, this is off; **Open when an agent
starts** in Settings creates and removes that file. Launching only happens on macOS; tests replace
the launcher (`tests/coding-agent-status-bar-launch.test.mjs`).

The installed file `~/.config/opencode/plugins/coding-agent-status-bar.js` only re-exports this file from
`<data>`, so after an update the new plugin loads the next time OpenCode starts. `install.sh` adds it if
it finds OpenCode.app in an Applications folder or the `opencode` command, or if it's there already.

## Codex Hooks (`coding-agent-status-bar-codex.py`)

Codex runs this script on its lifecycle events, as
`<data>/.venv/bin/python -I -S coding-agent-status-bar-codex.py <argument> || true`, with the event's
JSON on stdin. The script uses only the standard library, never prints, and always exits 0, so it
can't block or change anything Codex does. The `|| true` matters: if Python can't start the script
(moved, deleted, or denied by macOS privacy protection) it exits 2, and a `UserPromptSubmit` or
`PreToolUse` hook that exits 2 blocks your prompt or Codex's tool call.

| Codex event | Argument | Status file |
|---|---|---|
| `SessionStart` | `start` | Opens the app; writes `ready` unless this Codex process already wrote a status (skipped for `compact`) |
| `UserPromptSubmit`, `PreToolUse`, `PostToolUse` | `prompt`, `tool` | `busy`, approval cleared; `tool` set by `PreToolUse` only |
| `PermissionRequest` | `permission` | `busy`, waiting for approval, `tool` set |
| `Stop`, `Interrupt` | `stop` | `idle` |
| `SessionEnd` | `end` | Deleted |

Codex runs `SessionStart` lazily inside a session's first turn, so it keeps a status the same
Codex process already wrote. A file left by an earlier process, for example after Codex crashed
and the session was resumed, is replaced, because the app ignores files whose process has
exited. Each session writes `~/.config/coding-agent-status-bar/codex/<session id>.json` atomically, with
file mode `0600` in a `0700` directory:

```json
{"version": 1, "pid": 1234, "updated": 1790000000000, "directory": "/path/to/project",
 "status": "busy", "permission": false, "tool": false}
```

`pid` is the Codex process that ran the hook (a shell between them is skipped). `status` is
`ready`, `busy` or `idle`. `tool` is `true` from `PreToolUse` (or `PermissionRequest`) until the next
event, so a long tool call keeps showing as working. `PreToolUse` and `PostToolUse` run the same
command, which Codex trusts by its exact text, so the script tells them apart by `hook_event_name`. Files untouched for a day are removed at the next session start.

`python coding-agent-status-bar-codex.py install` adds one hook group per event to the end of
`~/.codex/hooks.json`, with a 3-second timeout, and backs the file up once to
`hooks.json.bak-coding-agent-status-bar`. Codex trusts hooks by their position and exact command, so
existing hooks are never moved, and re-running it changes nothing unless the command changed
(for example, from a version before 1.0, which ran from the project folder). `uninstall` removes only hooks whose command contains
`coding-agent-status-bar-codex.py`. Both refuse to rewrite a file they can't parse. Both also
treat `opencode-status-bar-codex.py`, the script's name before the app was renamed from
OpenCode Status Bar, as ours, and keep a `hooks.json.bak-opencode-status-bar` backup by
renaming it.

`SessionStart` opens the app the same way the OpenCode plugin does, unless
`~/.config/coding-agent-status-bar/no-autolaunch` exists.

## Claude Code Hooks (`coding-agent-status-bar-claude.py`)

A standalone script that works like the Codex one, run as
`<data>/.venv/bin/python -I -S coding-agent-status-bar-claude.py <argument> || true`. The `|| true`
matters: if Python can't start the script (moved, deleted, or denied by macOS privacy protection) it
exits 2, and a `UserPromptSubmit` or `PreToolUse` hook that exits 2 blocks your prompt or Claude's
tool call. Claude Code reports more than Codex, so its status files add `"question": true` while Claude
waits for an answer, and `"asked"`, when it last asked you for something in the current turn:

| Claude Code event | Argument | Status file |
|---|---|---|
| `SessionStart` | `start` | Opens the app; writes `ready` unless this Claude Code process already wrote a status (skipped for `compact`) |
| `UserPromptSubmit` | `prompt` | `busy`, approval, question, `tool` and `background` cleared |
| `PostToolUse`, `PostToolUseFailure` | `post` | `busy`, approval, question and `tool` cleared |
| `PreToolUse` | `pre` | `busy`, `tool` set, keeping a pending approval or question; `AskUserQuestion` sets the question |
| `PermissionRequest` | `permission` | `busy`, `tool` set, waiting for approval (or for an answer, for `AskUserQuestion`) |
| `Notification` | `notify` | `permission_prompt`: waiting for approval, unless the turn already finished; `elicitation_dialog`, `elicitation_url_dialog`: waiting for an answer; `idle_prompt`: `ready` unless the turn already finished |
| `Stop`, `StopFailure` | `stop` | `idle`, or `busy` with `background` set while `background_tasks` lists a task that is `running` |
| `SessionEnd` | `end` | Deleted |

`PreToolUse` keeps pending flags because a sub-agent's tools can start while the main session waits
for you. `asked` changes only with a new request. Claude Code reports some requests again: a
question as a tool and then as a permission request, and an approval once more as a notification a
few seconds later, when a parallel tool may have cleared the flag. Those keep the time of the first
report, so the app doesn't announce the same wait twice. Pressing Esc fires no event, so
`idle_prompt`, which Claude Code sends about a minute after a turn ends, clears interrupted turns;
it never resets a `Done` that is already showing.

A background task, such as a command run with `run_in_background` or a background sub-agent, can
outlive the turn. `Stop` lists those in `background_tasks`, so the session stays `busy` with
`"background": true`. When the last one ends, Claude Code starts a new turn to report it, and that
turn's `Stop` writes `idle`. Only `UserPromptSubmit`, `Stop` and a new process clear `background`.
While it is set, the turn has ended, so `idle_prompt` and a late `permission_prompt` change nothing.
Only each task's `status` is read, never its command or description.

`install` adds one hook group per event to the end of the `hooks` object in
`~/.claude/settings.json`, keeping every other setting and the file's permissions, and backs the
file up once to `settings.json.bak-coding-agent-status-bar`. As with the other apps' hook files, the
backup gets the same permissions, and one from an earlier version that more people can read is
tightened. Claude Code needs no trust step and picks
up changes on its own. `uninstall` removes only hooks whose command contains
`coding-agent-status-bar-claude.py`, and the `hooks` object too if nothing else is left in it.
Hooks and backups from the app's previous name are handled as for Codex.

### The Old Status Line

Earlier versions also set this script as Claude Code's status line
(`"statusLine": {"type": "command", "command": "<python> -I -S <script> statusline || true"}`) to learn
subscription usage, which the app no longer shows. Until you run `install.sh` again, Claude Code
keeps running that command, so `statusline` still exists: it prints nothing and writes nothing.
`install` and `uninstall` remove the entry if it's exactly the command above (also without
`|| true`, or with the script's previous name). Any other status line stays, even one that runs this
script as a part of it. Both also delete `claude-usage.json` and `dismissed-reminders.json`, which
earlier versions saved.

## Cursor Hooks (`coding-agent-status-bar-cursor.py`)

A standalone script like the Codex one, run as
`<data>/.venv/bin/python -I -S coding-agent-status-bar-cursor.py <argument> || printf ...` from
Cursor's user hooks in `~/.cursor/hooks.json`. Cursor runs these for its agent chats in the desktop
app and for the `agent` CLI:

| Cursor event | Argument | Status file |
|---|---|---|
| `sessionStart` | `start` | Opens the app; writes `ready` unless this Cursor process already wrote a status (skipped for cloud agents) |
| `beforeSubmitPrompt`, `postToolUse`, `postToolUseFailure` | `prompt`, `tool` | `busy` |
| `stop` | `stop` | `idle` (completed, aborted or failed) |
| `sessionEnd` | `end` | Deleted |

Cursor reads every hook's answer, so the script prints `{"continue": true}` for `prompt` and `{}`
otherwise, and never blocks anything. If Python can't start the script, it exits with 2, which
Cursor reads as a block; the `printf` after `||` gives the same answer instead and exits 0, so a
message is never held back. Each chat writes
`~/.config/coding-agent-status-bar/cursor/<conversation id>.json` in the Codex format; `permission`
is always `false` because Cursor sends no event while it waits for an approval or an answer.
`directory` is the chat's first workspace folder (Cursor passes `cwd` only for some tools). `pid` is
Cursor's extension host process, which lives as long as its window. Tool events from a subagent
carry `parent_tool_call_id` and are skipped: its chat already shows as working.

`install` adds one hook per event to the end of each list in `~/.cursor/hooks.json` (creating it
with `"version": 1` if needed), with a 3-second timeout, and backs the file up once to
`hooks.json.bak-coding-agent-status-bar`. Cursor reloads the file on its own. `uninstall` removes
only hooks whose command contains `coding-agent-status-bar-cursor.py`. Both refuse to rewrite a
file they can't parse.

Cursor also runs the hooks in `~/.claude/settings.json` for its own chats. The Claude Code script
ignores an event when its JSON has `cursor_version` or `CURSOR_VERSION` is set (Cursor sets it only
for hooks, not in its terminal), so Cursor chats aren't counted as Claude Code sessions, while
Claude Code started in Cursor's terminal still is.

## Antigravity Hooks (`coding-agent-status-bar-antigravity.py`)

A standalone script like the Cursor one, run as
`<data>/.venv/bin/python -I -S coding-agent-status-bar-antigravity.py <argument> || printf ...`
from a hook named `coding-agent-status-bar` in Antigravity's global `~/.gemini/config/hooks.json`.
The Antigravity app, its IDE and its CLI all run the hooks in that file:

| Antigravity event | Argument | Status file |
|---|---|---|
| `SessionStart` | `start` | Opens the app; writes `ready` unless this Antigravity process already wrote a status |
| `PreInvocation` (before each model call) | `turn` | `busy`, keeping a pending question |
| `PreToolUse` for `ask_question` | `ask` | `busy`, waiting for an answer |
| `PostToolUse` for `ask_question` | `answered` | `busy`, question cleared |
| `Stop` | `stop` | `idle`, or `busy` while `fullyIdle` is `false` (background tasks still run) |

Antigravity reads every hook's answer from its output, so the script always exits 0 and prints
`{}`, which changes nothing. `PreToolUse` answers need a decision, so for `ask_question` it prints
`{"decision": "allow"}`; that tool never asks for approval, so this changes nothing either. If
Python can't start the script, the `printf` after `||` gives the same answer. The tool hooks match
only `ask_question`, so other tool calls don't wait for this script, and it never answers for a
tool that may need your approval. Each conversation writes
`~/.config/coding-agent-status-bar/antigravity/<conversation id>.json` in the Claude Code format, with
`asked` only while a question is pending;
`permission` is always `false` because Antigravity sends no event while it waits for an approval.
`directory` is the conversation's first workspace folder, or `cwd` without one. Events from a
subagent, whose `rootConversationId` differs from its `conversationId` (Antigravity 2.38 and
later), are skipped: its conversation already shows as working. Antigravity sends no event when a
conversation ends, so files untouched for a day are removed at the next session start.

`hooks.json` maps hook names to events: tool events take `{"matcher": ..., "hooks": [...]}`
groups, and the others a plain list of handlers. `install` adds or replaces the
`coding-agent-status-bar` entry (and any other entry running this script, such as one from a moved
folder), with a 5-second timeout, and backs the file up once to
`hooks.json.bak-coding-agent-status-bar`. Antigravity loads it when it starts. `uninstall` removes
only that entry. Both refuse to rewrite a file they can't parse.

## Menu Bar App

`src/coding_agent_status_bar/core/monitor/hooks.py` reads the Codex, Claude Code, Cursor and
Antigravity status files. It skips malformed files and files whose process has exited. Each app
counts as running while its desktop app (`com.openai.codex`, `com.anthropic.claudefordesktop`,
`com.todesktop.230313mzl4w4u92`, `com.google.antigravity`) is open or any of its status files has a live process. Idle sessions are listed for 60 seconds, `ready` sessions aren't listed,
and a `busy` session without an event for 15 minutes counts as idle unless it's waiting for an
approval or an answer, or `"tool": true` says a tool call is running: a long build or render sends
no event until it ends. Claude Code's `"background": true`, for a background task that outlives the
turn, counts the same way. Then it counts as idle after 3 hours, because a tool you interrupt can end
without an event; Claude Code's `idle_prompt` usually clears it a minute later, and a session whose
process quits is skipped anyway. Files without `tool` or `background`, from earlier versions, count as neither. A file is also skipped if its process started after the file was written: then
the session's process has exited and another one got its ID. 5 seconds of difference are allowed, for
clock corrections.

`src/coding_agent_status_bar/core/processes.py` finds the app a session runs in. From the recorded
`pid`, it follows parent processes (through `sysctl`, which also sees other users' processes, such as
the `login` that Terminal starts) until `NSRunningApplication` knows one as a regular app, one with a
Dock icon. No app names are listed anywhere, and the hooks do no extra work for it. `launchd` started
the servers of tmux and ssh, so there the walk ends without an app. Clicking a session walks again,
then opens the app found by its path. If there's none, it opens the agent's desktop app, and if that
fails too, an alert says so.

`src/coding_agent_status_bar/core/events.py` compares each reading with the one before to find new
requests and finished turns. It tells them apart by time: `asked` (for Codex, `updated`) and, for a
finished turn, `updated` of an `idle` file. So a wait that's missing from a reading and comes back
isn't new, while an approval right after another one is. What's there when the app starts, or from
before you turned a switch on, isn't announced.

`src/coding_agent_status_bar/core/monitor/bridge.py` reads the OpenCode snapshots. It skips files that are
malformed, older than 15 seconds (or more than 5 seconds in the future, which allows for small clock
corrections), or written by a process that is no longer running, and it
merges duplicate sessions. Busy and retry sessions count as working. The dropdown lists sub-agents
under their session, or as their own rows if that session is no longer listed.

The app checks these files every 2 seconds, or at once when you click **Refresh**, and redraws and
logs only when the status changes. Its footprint is about 36 MB with 5
threads (measured on macOS 26). Its only dependencies are rumps and loguru.

## Native Launcher (`launcher.m`)

The app bundle's executable embeds Python rather than running a separate `python` process.
A script that starts a bare Python interpreter loses the app's identity, and on macOS 26 the
menu bar item then fails to appear.

`install.sh` compiles `launcher.m` against the uv-managed Python in `<data>/.venv`, which provides the
required shared `libpython`. Running the executable with `--check` prints the bundle identifier
and verifies the Python imports without starting the app. Launcher output goes to
`~/Library/Logs/CodingAgentStatusBar/launcher.log`; when that's over 1 MB at startup, it's renamed to
`launcher.log.1`, replacing the previous one.
