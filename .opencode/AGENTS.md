# Project Instructions: Coding Agent Status Bar

A macOS menu bar app showing whether Claude Code, Codex and Antigravity, and optionally Cursor and
OpenCode, are working, done, or waiting for the user. Read `DEVELOPMENT.md` for the layout.

## Scope

- The app's runtime path is: `integrations/coding-agent-status-bar.js` (plugin) → snapshot files →
  `core/monitor/bridge.py` → `app/` and `ui/menu.py`. Codex, Claude Code, Cursor and Antigravity
  follow the same path through their hook scripts, `integrations/coding-agent-status-bar-<app>.py`,
  and `core/monitor/hooks.py`. Prefer changes there.
- Keep runtime dependencies to `rumps` and `loguru`; the app should stay small (about 36 MB).
- The app makes no network requests and never reads the apps' own session files.
  The plugin and the hooks must not write prompts, messages, tool arguments, tool output, or
  credentials. Notifications name only the app and the project folder.
- The installed app, hooks and plugin run from `~/.local/share/coding-agent-status-bar`, never from the
  project folder. Their paths must stay the same between versions: Codex stops trusting hooks whose
  command changes.
- Menu bar and dropdown icons are monochrome SF Symbol templates, except yellow for attention states.
  List apps in the order of `APPS` in `core/apps.py`.
  Don't add emoji to menu text.

## Git Workflow

- Never commit or push directly to `main`. Make every change on a new branch from an up-to-date
  `main`, named for the change (such as `settings-window` or `fix-idle-label`).
- Run the Python and plugin tests and `make lint` before committing.
- Push the branch and open a pull request against `main` in
  `haoyangzhang99/CodingAgentStatusBar` (pass `--repo`; the `upstream` remote is the original
  project and must never get pull requests).
- Merge only when the user asks. Delete the branch after merging, then update local `main`.

## Commands

```sh
uv run pytest tests/ -q                                  # Python tests
node --test --experimental-test-module-mocks tests/*.test.mjs   # plugin tests
make run                                                 # run from source
make install                                             # install this version of the app and hooks
```

## Code Analysis Tools

`tools/pycode` wraps jedi, ruff, radon, and vulture. Add `--json` for machine-readable output.

```sh
uv run python -m tools.pycode goto <file>:<line>:<col>   # also: refs, hover
uv run python -m tools.pycode symbols <file>
uv run python -m tools.pycode lint [--fix] <path>        # also: check (formatting)
uv run python -m tools.pycode complexity <path>          # also: maintainability, dead-code
uv run python -m tools.pycode report <path>
```
