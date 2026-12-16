# Security

## Reporting a problem

Please report security problems privately: open the repository's **Security** tab and choose
[**Report a vulnerability**](https://github.com/haoyangzhang99/CodingAgentStatusBar/security/advisories/new).
Don't open a public issue for them.

Only the latest version gets fixes.

## What to look at

This app adds commands to your coding agents' settings, which the agents then run. These are the parts
where a mistake would matter most:

- **The hook scripts and the OpenCode plugin** in `integrations/`. They receive an agent's events,
  which can contain prompts and tool input. They must only ever write down the session ID, title
  (OpenCode only), project folder, process ID and status, in files only you can read.
- **Installing and uninstalling**: `install.sh`, `uninstall.sh` and the hook scripts' `install` and
  `uninstall`. They change files that can hold secrets, such as Claude Code's `settings.json`, so
  backups and temporary copies must never be easier to read than the original.
- **Network access**: the app, the hooks and the plugin make none. Only installing does, when uv
  downloads Python and the two libraries the app uses, at the versions and checksums in `uv.lock`.
