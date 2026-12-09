import json
import os
import re
import shlex

VALUE_FLAGS = frozenset({
    "--model", "--permission-mode", "--settings", "--agent", "--agents",
    "--append-system-prompt", "--system-prompt", "--name", "-n",
    "--output-format", "--input-format", "--setting-sources",
    "--fallback-model", "--effort", "--max-turns", "--max-budget-usd",
    "--permission-prompt-tool", "--debug-file", "--session-name",
    "--betas", "--ide", "--teammate-mode", "--worktree", "-w",
})

VARIADIC_FLAGS = frozenset({
    "--add-dir", "--allowedTools", "--allowed-tools", "--disallowedTools",
    "--disallowed-tools", "--mcp-config", "--plugin-dir", "--tools",
})

BOOL_FLAGS = frozenset({
    "--dangerously-skip-permissions", "--allow-dangerously-skip-permissions",
    "--verbose", "--debug", "-d", "--chrome", "--no-chrome", "--bare",
    "--strict-mcp-config", "--mcp-debug", "--disable-slash-commands",
    "--include-partial-messages", "--replay-user-messages",
    "--no-session-persistence", "--brief", "--help", "-h", "--version", "-v",
})

DROP_VALUE_FLAGS = frozenset({"--session-id", "--resume", "-r", "--from-pr"})
DROP_BOOL_FLAGS = frozenset({
    "--continue", "-c", "--fork-session", "-p", "--print",
})


def _is_flag(token):
    return token.startswith("-") and token != "-"


def filter_args(argv):
    out = []
    i = 0
    n = len(argv)
    while i < n:
        tok = argv[i]
        if not _is_flag(tok):
            i += 1
            continue
        if "=" in tok and tok.startswith("--"):
            if tok.split("=", 1)[0] not in DROP_VALUE_FLAGS | DROP_BOOL_FLAGS:
                out.append(tok)
            i += 1
            continue
        if tok in DROP_BOOL_FLAGS:
            i += 1
            continue
        if tok in DROP_VALUE_FLAGS:
            i += 1
            if i < n and not _is_flag(argv[i]):
                i += 1
            continue
        if tok in VARIADIC_FLAGS:
            out.append(tok)
            i += 1
            while i < n and not _is_flag(argv[i]):
                out.append(argv[i])
                i += 1
            continue
        if tok in VALUE_FLAGS:
            out.append(tok)
            i += 1
            if i < n and not _is_flag(argv[i]):
                out.append(argv[i])
                i += 1
            continue
        out.append(tok)
        i += 1
        if tok in BOOL_FLAGS:
            continue
        if tok.startswith("--") and i < n and not _is_flag(argv[i]):
            out.append(argv[i])
            i += 1
    return out


def session_id_from_argv(argv):
    for i, tok in enumerate(argv):
        if tok in ("--resume", "-r", "--session-id") and i + 1 < len(argv):
            nxt = argv[i + 1]
            if not _is_flag(nxt):
                return nxt
        for prefix in ("--resume=", "--session-id="):
            if tok.startswith(prefix):
                return tok[len(prefix):]
    return None


def find_claude_process(processes):
    for proc in processes or []:
        argv = proc.get("argv") or []
        if argv and os.path.basename(argv[0]) == "claude":
            return proc
    return None


def parse_config_dir_from_ps(text):
    match = re.search(r"(?:^|\s)CLAUDE_CONFIG_DIR=(\S+)", text or "")
    return match.group(1) if match else None


def _norm(path):
    return os.path.normpath(os.path.expanduser(path)) if path else None


def launcher_for_config_dir(profiles, config_dir, home=None):
    home = home or os.path.expanduser("~")
    target = _norm(config_dir) if config_dir else os.path.normpath(os.path.join(home, ".claude"))
    for profile in profiles:
        if _norm(profile.get("config_dir")) == target:
            return profile.get("command")
    return None


def resolve_pane(context_json, env):
    if context_json:
        try:
            ctx = json.loads(context_json)
        except ValueError:
            ctx = {}
        if isinstance(ctx, dict) and ctx.get("focused_pane_id"):
            return ctx["focused_pane_id"]
    return env.get("HERDR_PANE_ID") or None


def is_spawn_record(record):
    return isinstance(record, dict) and record.get("kind") == "spawn"


def build_command(launcher, session_id, args, resume, claude_cwd=None, shell_cwd=None):
    parts = [launcher]
    if resume and session_id:
        parts += ["--resume", session_id]
    parts += list(args)
    cmd = shlex.join(parts)
    if claude_cwd and claude_cwd != shell_cwd:
        cmd = "cd " + shlex.quote(claude_cwd) + " && " + cmd
    return "clear && " + cmd


def pane_session_id(pane_info):
    session = (pane_info or {}).get("agent_session") or {}
    return session.get("value") if session.get("kind") == "id" else None
