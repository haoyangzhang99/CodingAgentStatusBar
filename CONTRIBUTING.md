# Contributing

Bug reports, ideas and pull requests are welcome. For anything bigger than a small fix, please open an
issue first, so that you don't put work into something that doesn't fit.

## What fits

- The app shows at a glance what your coding agents are doing, and stays small. `rumps` and `loguru`
  are its only dependencies, and that should stay so.
- It makes no network requests, and never reads the agents' own session files.
- The hooks and the plugin never write prompts, messages, tool names, tool input or output, or
  credentials, and never block or slow down an agent.
- Only show what an agent really reports. A missing status is better than a guess.

## Making a change

```sh
git clone https://github.com/haoyangzhang99/CodingAgentStatusBar.git
cd CodingAgentStatusBar
uv sync
make run     # quit the installed app first
make test    # needs Node.js 22.3 or later for the plugin tests
make lint
```

1. Make the change on a new branch, with a test.
2. Run `make test` and `make lint`. The same checks run on your pull request.
3. Add a line to [CHANGELOG.md](CHANGELOG.md) if people using the app will notice it.
4. Open a pull request against `main`.

[DEVELOPMENT.md](DEVELOPMENT.md) describes the code and how to debug it, and
[integrations/README.md](integrations/README.md) how each agent is connected.

Security problems: see [SECURITY.md](SECURITY.md).
