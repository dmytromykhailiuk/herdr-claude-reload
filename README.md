# herdr-claude-reload

Herdr plugin with two actions for a pane running Claude Code:

- `reload` (`reload.py resume`): exits Claude and relaunches it in the same pane with the same launcher
  (`personal-claude` / `work-claude`) and `--resume <same session id>`, keeping the original flags.
- `restart` (`reload.py fresh`): the same without `--resume`, so a new session starts.

## Install

```sh
herdr plugin link /Users/dmitromykhailiuk/Desktop/npm-packages/herdr-claude-reload
herdr plugin action list --plugin dmytromykhailiuk.herdr-claude-reload
```

Keybindings in `~/.config/herdr/config.toml` (then `herdr server reload-config`):

```toml
[[keys.command]]
key = "prefix+u"
type = "plugin_action"
command = "dmytromykhailiuk.herdr-claude-reload.reload"
description = "reload Claude (resume)"

[[keys.command]]
key = "prefix+shift+u"
type = "plugin_action"
command = "dmytromykhailiuk.herdr-claude-reload.restart"
description = "restart Claude (fresh)"
```

`prefix` is `ctrl+b`: `ctrl+b` then `u` reloads, `ctrl+b` then `shift+u` restarts. Neither needs `alt`, so they work in any terminal; `prefix+r` and `prefix+shift+r` are taken by herdr.

## How it works

1. The target pane is `focused_pane_id` from `HERDR_PLUGIN_CONTEXT_JSON`, falling back to `HERDR_PANE_ID`.
2. A pane without a Claude agent only gets a notification. Sub-agent panes started by herdr-agents are refused.
3. The launcher comes from `CLAUDE_CONFIG_DIR` of the claude process (`ps eww`) matched against `claude-profile list --json`;
   unset means personal. Fallback: `claude-profile cmd <session id>`.
4. Original args are kept; `--resume/-r`, `--continue/-c`, `--session-id`, `--fork-session`, `-p/--print`, `--from-pr`
   and the trailing prompt are dropped.
5. Exit: `esc` and wait for idle if Claude is working or blocked, `ctrl+c` (clears the whole input draft, verified for
   multi-line drafts), `/exit`, wait up to 15 s for the process to go away, then `SIGTERM` and 5 s more. Never `SIGKILL`.
6. `herdr pane run` relaunches with `clear && ` first (with a `cd` if the Claude cwd differs from the pane cwd), then waits for the agent to
   become idle and shows a notification.

Every step is logged to stderr (visible in the herdr plugin log).

## Web UI buttons

`web-ui/tab-reload.patch` adds reload/restart buttons to the tab strip of the `devswha.herdr-web-ui` plugin, and
`bin/apply-web-ui-patch` applies it and rebuilds. The `[[startup]]` entry runs it with `--if-needed --notify` so the patch
is re-applied after a web UI update.

## Tests

```sh
python3 -m unittest discover tests
```

Python 3 standard library only; the interpreter path in `herdr-plugin.toml` mirrors the herdr-agents plugin.
