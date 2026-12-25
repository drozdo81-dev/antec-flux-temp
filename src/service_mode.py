"""Switch the packaged display service between desktop login and boot."""
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

MARKER = Path("/etc/antec-flux-temp/system-mode")
UNIT = "antec-flux-temp.service"
SYSTEMCTL = "/usr/bin/systemctl"
UDEVADM = "/usr/bin/udevadm"


def _run(*args, expected=(0,)):
    result = subprocess.run(args, stdout=subprocess.PIPE, text=True,
                            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
    if result.returncode not in expected:
        raise OSError(f"{' '.join(args)} exited with status {result.returncode}")
    return result.stdout.strip()


def _managers():
    # Match the per-UID managers used by Debian's deb-systemd-invoke.
    rows = _run(SYSTEMCTL, "list-units", "--no-legend", "--plain", "--full",
                "--state=running", "user@*.service")
    for row in rows.splitlines():
        match = re.match(r"user@([0-9]+)\.service\s", row)
        if match:
            yield SYSTEMCTL, "--user", f"--machine={match[1]}@"


def _active(manager, unit):
    state = _run(*manager, "is-active", unit, expected=(0, 3, 4))
    return state in ("active", "activating", "reloading")


def _confirm_started(managers):
    # Type=exec only confirms that Python started. Allow early configuration
    # errors or a busy display lock to surface before reporting success.
    if not managers:
        return  # Login mode with no eligible graphical session.
    time.sleep(2)
    for manager in managers:
        if _run(*manager, "is-active", UNIT, expected=(0, 3, 4)) == "active":
            return
    raise OSError(f"{UNIT} did not stay active, check the service journal")


def _activate_system():
    # Gate new logins before enumerating existing sessions. Do not start the
    # boot unit if a running user manager could not stop its copy.
    MARKER.touch(mode=0o644)
    for manager in _managers():
        _run(*manager, "daemon-reload")
        if _active(manager, UNIT):
            _run(*manager, "stop", UNIT)
    _run(UDEVADM, "control", "--reload-rules")
    _run(UDEVADM, "trigger", "--settle", "--action=change", "--subsystem-match=usb",
         "--attr-match=idVendor=2022", "--attr-match=idProduct=0522",
         "--attr-match=bcdDevice=0006")
    _run(SYSTEMCTL, "enable", "--now", UNIT)
    _confirm_started([(SYSTEMCTL,)])


def _activate_user():
    # Keep the login gate closed until PID 1 has released the panel.
    _run(SYSTEMCTL, "disable", "--now", UNIT)
    MARKER.unlink(missing_ok=True)
    started = []
    for manager in _managers():
        _run(*manager, "daemon-reload")
        if not _active(manager, "graphical-session.target"):
            continue
        state = _run(*manager, "is-enabled", UNIT, expected=(0, 1))
        if state not in ("masked", "masked-runtime"):
            _run(*manager, "start", UNIT)
            started.append(manager)
    _confirm_started(started)


def _interrupt(signum, frame):
    raise KeyboardInterrupt


def _switch(mode):
    previous = "system" if MARKER.exists() else "user"
    actions = {"system": _activate_system, "user": _activate_user}
    signals = (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)
    with ExitStack() as cleanup:
        for sig in signals:
            cleanup.callback(signal.signal, sig, signal.signal(sig, _interrupt))
        try:
            actions[mode]()
        except (OSError, KeyboardInterrupt):
            # A second interrupt must not leave the original mode half restored.
            for sig in signals:
                signal.signal(sig, signal.SIG_IGN)
            if mode != previous:
                try:
                    actions[previous]()
                except OSError as err:
                    print(f"Could not restore {previous} mode: {err}", file=sys.stderr)
            raise


def switch_mode(mode):
    if mode not in ("system", "user"):
        raise ValueError("invalid service mode")
    if os.geteuid() != 0:
        print(f"Run sudo antec-flux-temp --service-mode {mode}", file=sys.stderr)
        return 2
    try:
        # Never interleave two privileged changes. The package owns this
        # directory, and sessions only need search permission on it.
        fd = os.open(MARKER.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            _switch(mode)
        finally:
            os.close(fd)
    except OSError as err:
        print(f"Service mode change failed: {err}", file=sys.stderr)
        return 1
    print(f"Service mode: {mode}")
    return 0
