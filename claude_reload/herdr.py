import json
import os
import subprocess


class HerdrError(RuntimeError):
    pass


def herdr_bin(env=None):
    env = env if env is not None else os.environ
    return env.get("HERDR_BIN_PATH") or "herdr"


def _run(args, env=None, timeout=30, check=True):
    cmd = [herdr_bin(env)] + list(args)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise HerdrError("%s failed (%d): %s" % (" ".join(cmd[:4]), proc.returncode, proc.stderr.strip() or proc.stdout.strip()))
    return proc


def _result(args, env=None, timeout=30):
    proc = _run(args, env=env, timeout=timeout)
    try:
        return json.loads(proc.stdout)["result"]
    except (ValueError, KeyError) as exc:
        raise HerdrError("bad output from herdr %s: %s" % (" ".join(args[:2]), exc))


def pane_get(pane):
    return _result(["pane", "get", pane])["pane"]


def process_info(pane):
    return _result(["pane", "process-info", "--pane", pane])["process_info"]


def send_keys(pane, *keys):
    _run(["pane", "send-keys", pane, *keys])


def send_text(pane, text):
    _run(["pane", "send-text", pane, text])


def run_in_pane(pane, command):
    _run(["pane", "run", pane, command])


def agent_wait(pane, statuses, timeout_ms):
    args = ["agent", "wait", pane]
    for status in statuses:
        args += ["--until", status]
    args += ["--timeout", str(timeout_ms)]
    proc = _run(args, timeout=timeout_ms / 1000 + 10, check=False)
    return proc.returncode == 0


def notify(title, body=None, sound=None):
    args = ["notification", "show", title]
    if body:
        args += ["--body", body]
    if sound:
        args += ["--sound", sound]
    _run(args, check=False)
