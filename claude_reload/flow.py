import json
import os
import shlex
import signal
import subprocess
import sys
import time

from . import core, herdr

LAUNCH_DIR = os.path.expanduser("~/.local/state/herdr-agents/launches")
EXIT_TIMEOUT = 15.0
TERM_TIMEOUT = 5.0
STARTUP_TIMEOUT = 20.0
READY_TIMEOUT_MS = 60000


class Abort(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def log(message):
    print("[claude-reload] " + message, file=sys.stderr, flush=True)


def tool_env():
    env = dict(os.environ)
    local_bin = os.path.expanduser("~/.local/bin")
    env["PATH"] = local_bin + os.pathsep + env.get("PATH", "")
    return env


def read_launch_record(session_id):
    if not session_id:
        return None
    try:
        with open(os.path.join(LAUNCH_DIR, session_id + ".json")) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def process_env_text(pid):
    proc = subprocess.run(["ps", "eww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True)
    return proc.stdout


def claude_profiles():
    proc = subprocess.run(["claude-profile", "list", "--json"], capture_output=True, text=True, env=tool_env())
    if proc.returncode != 0:
        return []
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return []


def detect_launcher(pid, session_id):
    config_dir = core.parse_config_dir_from_ps(process_env_text(pid))
    log("CLAUDE_CONFIG_DIR=%s" % (config_dir or "<unset>"))
    launcher = core.launcher_for_config_dir(claude_profiles(), config_dir)
    if launcher:
        return launcher
    if session_id:
        proc = subprocess.run(["claude-profile", "cmd", session_id], capture_output=True, text=True, env=tool_env())
        if proc.returncode == 0:
            try:
                tokens = shlex.split(proc.stdout)
            except ValueError:
                tokens = []
            if tokens:
                return tokens[0]
    raise Abort("Could not determine the Claude launcher for CLAUDE_CONFIG_DIR=%s" % (config_dir or "<unset>"))


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_gone(pid, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.3)
    return not pid_alive(pid)


def exit_claude(pane, pid, status):
    if status in ("working", "blocked"):
        log("status=%s: sending esc" % status)
        herdr.send_keys(pane, "esc")
        herdr.agent_wait(pane, ["idle"], 10000)
    log("clearing draft and sending /exit")
    herdr.send_keys(pane, "ctrl+c")
    time.sleep(0.4)
    herdr.send_text(pane, "/exit")
    time.sleep(0.3)
    herdr.send_keys(pane, "enter")
    if wait_gone(pid, EXIT_TIMEOUT):
        return
    log("still alive after %ss: SIGTERM" % int(EXIT_TIMEOUT))
    os.kill(pid, signal.SIGTERM)
    if not wait_gone(pid, TERM_TIMEOUT):
        raise Abort("Claude did not exit (pid %d)" % pid)


def wait_new_claude(pane, old_pid):
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        proc = core.find_claude_process(herdr.process_info(pane).get("foreground_processes"))
        if proc and proc.get("pid") != old_pid:
            return True
        time.sleep(0.5)
    return False


def execute(mode, env):
    pane = core.resolve_pane(env.get("HERDR_PLUGIN_CONTEXT_JSON"), env)
    if not pane:
        raise Abort("No pane in action context")
    resume = mode == "resume"
    info = herdr.pane_get(pane)
    if info.get("agent") != "claude":
        herdr.notify("Claude reload", "Pane %s is not a Claude pane" % pane)
        log("not a claude pane")
        return 0

    proc = core.find_claude_process(herdr.process_info(pane).get("foreground_processes"))
    if not proc:
        raise Abort("Claude process not found in pane %s" % pane)
    pid = proc["pid"]
    argv = proc.get("argv") or []

    session_id = core.pane_session_id(info) or core.session_id_from_argv(argv)
    if resume and not session_id:
        raise Abort("No session id for pane %s" % pane)

    if core.is_spawn_record(read_launch_record(session_id)):
        herdr.notify("Claude reload", "Sub-agent pane: reload would break its result handoff")
        log("spawn record: refusing")
        return 0

    launcher = detect_launcher(pid, session_id)
    args = core.filter_args(argv[1:])
    command = core.build_command(launcher, session_id, args, resume, proc.get("cwd"), info.get("cwd"))
    log("mode=%s pid=%d session=%s" % (mode, pid, session_id))
    log("relaunch command: %s" % command)

    exit_claude(pane, pid, info.get("agent_status"))
    time.sleep(0.5)
    herdr.run_in_pane(pane, command)

    short = (session_id or "")[:8]
    if wait_new_claude(pane, pid) and herdr.agent_wait(pane, ["idle", "blocked"], READY_TIMEOUT_MS):
        herdr.notify("Claude reloaded" if resume else "Claude restarted", "session %s" % short if resume else None)
    else:
        herdr.notify("Claude relaunch started", "Not ready yet; check the pane")
    return 0


def run(argv, env):
    if len(argv) != 1 or argv[0] not in ("resume", "fresh"):
        print("usage: reload.py resume|fresh", file=sys.stderr)
        return 2
    return execute(argv[0], env)


def main(argv):
    try:
        return run(argv, os.environ)
    except Abort as exc:
        log("abort: %s" % exc)
        herdr.notify("Claude reload failed", str(exc), "request")
        return exc.code
    except (herdr.HerdrError, OSError, subprocess.SubprocessError) as exc:
        log("error: %s" % exc)
        herdr.notify("Claude reload failed", str(exc), "request")
        return 1
