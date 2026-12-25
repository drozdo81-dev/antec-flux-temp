#!/usr/bin/python3 -I
"""Antec FLUX Pro 2022:0522 rev. 0006. Read temperatures only."""
import argparse
import ctypes as c
import fcntl
import json
import os
from pathlib import Path
import platform
import pwd
import re
import signal
import subprocess
import sys
import tempfile
import time
from typing import NamedTuple

try:
    import tomllib
except ImportError:  # Python 3.8–3.10
    import tomli as tomllib

VERSION = "1.2.0"
P, I, U = c.c_void_p, c.c_int, c.c_uint
HWMON = Path("/sys/class/hwmon")
USB_SYS = Path("/sys/bus/usb/devices")
SYSTEM_DIR = Path("/etc/antec-flux-temp")
CPU = GPU = "auto"
SAMPLE_INTERVAL = 2.0
REFRESH = 0.5
PCI_ID = r"[0-9a-f]{4,8}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]"
UUID = r"gpu-[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"


def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.argtypes, f.restype = args, result
    return f


try:
    nv = c.CDLL("libnvidia-ml.so.1")
    init = bind(nv, "nvmlInit_v2", I)
    shutdown = bind(nv, "nvmlShutdown", I)
    get_count = bind(nv, "nvmlDeviceGetCount_v2", I, c.POINTER(U))
    get_gpu = bind(nv, "nvmlDeviceGetHandleByIndex_v2", I, U, c.POINTER(P))
    get_temp = bind(nv, "nvmlDeviceGetTemperature", I, P, U, c.POINTER(U))
except (OSError, AttributeError):
    nv = None

try:
    get_uuid = bind(nv, "nvmlDeviceGetUUID", I, P, c.c_char_p, U)
except AttributeError:
    get_uuid = None

ready = False
nv_retry_at = 0
nv_delay = 2
cpu_source = gpu_source = None


def reset_nvml():
    global ready
    if ready:
        ready = False
        shutdown()


def nvidia():
    global nv_retry_at, nv_delay
    if nv is None or time.monotonic() < nv_retry_at:
        return None
    value = nvidia_sample()
    if value is None:
        # A stale session needs resetting, but a missing GPU can stay absent.
        reset_nvml()
        nv_retry_at = time.monotonic() + nv_delay
        nv_delay = min(60, nv_delay * 2)
    else:
        nv_retry_at, nv_delay = 0, 2
    return value


def nvidia_cards(choice="auto", inventory=False):
    """Yield (selector, index, reading) without relying on UUID support."""
    global ready
    if nv is None:
        return
    if not ready:
        ready = init() == 0
    count, handle, temp = U(), P(), U()
    if not ready or get_count(c.byref(count)):
        return
    by_uuid = choice.startswith("nvidia:gpu-")
    indices = range(count.value) if choice == "auto" or by_uuid else (int(choice[7:]),)
    for index in indices:
        if index >= count.value or get_gpu(index, c.byref(handle)):
            continue
        selector = f"nvidia:{index}"
        if (inventory or by_uuid) and get_uuid is not None:
            buf = c.create_string_buffer(96)
            if not get_uuid(handle, buf, len(buf)):
                uuid = buf.value.decode("ascii", "replace")
                if re.fullmatch(UUID, uuid.lower()):
                    selector = "nvidia:" + uuid
        if by_uuid and selector.lower() != choice:
            continue
        value = None
        if not get_temp(handle, 0, c.byref(temp)) and temp.value <= 125:
            value = temp.value * 1000
        yield selector, index, value


def nvidia_sample():
    global gpu_source
    for selector, _, value in nvidia_cards(GPU):
        if value is not None:
            gpu_source = selector
            return value
    return None


def read(path):
    try:
        return path.read_text().strip().lower()
    except (OSError, UnicodeError):
        return ""


def channel_kind(driver, name, label):
    if driver == "k10temp":
        if re.fullmatch(r"tccd[0-9]+", label):
            return "manual"
        return {"tdie": "cpu", "tctl": "fallback"}.get(label)
    if driver == "coretemp":
        if label.startswith("package id "):
            return "cpu"
        if label.startswith("core "):
            return "fallback"
    if driver == "amdgpu":
        if label == "edge" or (not label and name == "temp1_input"):
            return "gpu"
    if driver in ("xe", "i915"):
        if label in ("gpu", "package") or (driver == "xe" and label == "pkg"):
            return "gpu"
        if not label and (name == "temp1_input" or
                          (driver == "xe" and name == "temp2_input")):
            return "gpu"
    return None


channels = {}
rescan_at = 0


class Channel(NamedTuple):
    path: Path
    driver: str
    label_file: Path
    label: str
    location: str

    @property
    def selector(self):
        channel = re.sub(r"[^a-z0-9]+", "-", self.label).strip("-")
        return f"hwmon:{self.driver}:{self.location}:{channel or self.path.stem.split('_')[0]}"


def location_of(dev):
    # Kernel hwmonN numbering changes after reboot or driver reload.
    for name in reversed(dev.parts):
        if re.fullmatch(PCI_ID, name) or re.fullmatch(r"coretemp\.[0-9]+", name):
            return name
    return "platform"


def discover():
    global rescan_at
    channels.clear()
    for dev in sorted(HWMON.glob("hwmon*")):
        try:
            dev = dev.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        driver = read(dev / "name")
        if driver not in {"k10temp", "coretemp", "amdgpu", "xe", "i915"}:
            continue
        for path in sorted(dev.glob("temp*_input")):
            label_file = path.with_name(path.name.replace("_input", "_label"))
            label = read(label_file)
            kind = channel_kind(driver, path.name, label)
            if kind:
                sensor = Channel(path, driver, label_file, label, location_of(dev))
                channels.setdefault(kind, []).append(sensor)
    rescan_at = time.monotonic() + 60


def temperature(path):
    try:
        value = int(read(path))
    except ValueError:
        return None
    return value if 0 <= value <= 125000 else None


def hottest(kinds, choice):
    # Revalidate cached paths after device changes. Scan only once per retry.
    for attempt in range(2):
        if time.monotonic() >= rescan_at:
            discover()
        best = None, None
        stale = False
        matches = 0
        for kind in kinds:
            for sensor in channels.get(kind, ()):
                if choice.startswith("hwmon:") and sensor.selector != choice:
                    continue
                if choice.startswith("pci:") and sensor.location != choice[4:]:
                    continue
                if (read(sensor.path.parent / "name") != sensor.driver
                        or read(sensor.label_file) != sensor.label):
                    stale = True
                    continue
                matches += 1
                value = temperature(sensor.path)
                if value is None:
                    # Sleeping GPUs may retain a channel with no current value.
                    if not sensor.path.exists():
                        stale = True
                elif best[0] is None or value > best[0]:
                    best = value, sensor.selector
        if not stale or attempt:
            if choice.startswith("hwmon:") and matches > 1:
                return None, None
            return best
        discover()


def cpu():
    global cpu_source
    if CPU == "auto":
        value, cpu_source = hottest(("cpu",), CPU)
        if value is None:
            value, cpu_source = hottest(("fallback",), CPU)
    else:
        value, cpu_source = hottest(("cpu", "fallback", "manual"), CPU)
    return value


def gpu():
    global gpu_source
    gpu_source = None
    if GPU == "none":
        return None
    if GPU == "auto" or GPU.startswith("nvidia:"):
        value = nvidia()
        if value is not None or GPU != "auto":
            return value
    value, gpu_source = hottest(("gpu",), GPU)
    return value


def digits(value):
    if value is None or not 0 <= value <= 125000:
        return bytes([238]) * 3
    return bytes(map(int, f"{min(999, (value + 50) // 100):03d}"))


def frame(a, b):
    data = bytes.fromhex("55 aa 01 01 06") + digits(a) + digits(b)
    return data + bytes([sum(data) % 256])


usb = c.CDLL("libusb-1.0.so.0")
start = bind(usb, "libusb_init", I, P)
finish = bind(usb, "libusb_exit", None, P)
opening = bind(usb, "libusb_open_device_with_vid_pid", P, P, c.c_ushort, c.c_ushort)
device = bind(usb, "libusb_get_device", P, P)
get_bus = bind(usb, "libusb_get_bus_number", c.c_ubyte, P)
get_addr = bind(usb, "libusb_get_device_address", c.c_ubyte, P)
claim = bind(usb, "libusb_claim_interface", I, P, I)
send = bind(usb, "libusb_interrupt_transfer", I, P, c.c_ubyte, c.c_char_p,
            I, c.POINTER(I), U)
release = bind(usb, "libusb_release_interface", I, P, I)
close = bind(usb, "libusb_close", None, P)


class MissingPanel(OSError):
    """No matching display is currently attached."""


def panels():
    return [p.parent for p in USB_SYS.glob("*/idVendor")
            if read(p) == "2022" and read(p.parent / "idProduct") == "0522"]


def address():
    matches = panels()
    if not matches:
        raise MissingPanel("Display is not connected")
    if len(matches) != 1:
        raise OSError("Expected one display")
    dev = matches[0]
    ep = dev.with_name(dev.name + ":1.0") / "ep_03"
    if (read(dev / "bcdDevice") != "0006" or read(ep / "direction") != "out"
            or read(ep / "type") != "interrupt"):
        raise OSError("Unexpected USB descriptor")
    try:
        return int(read(dev / "busnum")), int(read(dev / "devnum"))
    except ValueError as err:
        raise OSError("Waiting for USB address") from err


def connect():
    bus, num = address()
    node = f"/dev/bus/usb/{bus:03d}/{num:03d}"
    if not os.access(node, os.R_OK | os.W_OK):
        raise PermissionError("Waiting for session access to display")
    h = opening(None, 0x2022, 0x0522)
    if not h:
        raise OSError("Cannot open USB, check uaccess")
    try:
        dev = device(h)
        if (not dev or (get_bus(dev), get_addr(dev)) != (bus, num)
                or address() != (bus, num)):
            raise OSError("Display changed while opening")
        err = claim(h, 0)
        if err == -6:
            raise OSError("claim: display is busy, check for another running service")
        if err:
            raise OSError(f"claim: {err}")
        return h
    except BaseException:
        close(h)
        raise


def write(h, data):
    n = I()
    err = send(h, 3, data, len(data), c.byref(n), 1000)
    if err or n.value != len(data):
        raise OSError(f"USB error {err}, transferred {n.value}")


def report(a, b, last):
    over = tuple(name for name, value in (("CPU", a), ("GPU", b))
                 if value is not None and value > 99900)
    state = a is None, b is None, cpu_source, gpu_source, over
    if state != last:
        print(f"USB OK 12 bytes, CPU {a} m°C ({cpu_source}), GPU {b} m°C ({gpu_source})",
              flush=True)
        if over:
            print(f"Warning: {', '.join(over)} exceeds panel limit 99.9 °C",
                  file=sys.stderr, flush=True)
    return state


def reset_sensors():
    global rescan_at, nv_retry_at, nv_delay
    reset_nvml()
    rescan_at, nv_retry_at, nv_delay = 0, 0, 2


def suspended_time():
    # CLOCK_BOOTTIME includes time asleep. CLOCK_MONOTONIC excludes it.
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def next_deadline(previous, interval):
    # Keep a steady cadence. Skip missed ticks after slow I/O.
    now = time.monotonic()
    target = previous + interval
    return target if target > now else now + interval


def display(once):
    delay = 0.25
    problem = None
    suspended = suspended_time()
    while True:
        h = None
        try:
            h = connect()
            last = None
            started = next_sample = next_refresh = time.monotonic()
            while True:
                offset = suspended_time()
                if offset - suspended > 0.1:
                    print("Resume detected. Refreshing sensors.", flush=True)
                    reset_sensors()
                    next_sample = next_refresh = time.monotonic()
                    last = None
                suspended = offset
                now = time.monotonic()
                if now >= next_sample:
                    a, b = cpu(), gpu()
                    payload = frame(a, b)
                    next_sample = next_deadline(next_sample, SAMPLE_INTERVAL)
                if now >= next_refresh:
                    write(h, payload)
                    last = report(a, b, last)
                    if once:
                        return
                    next_refresh = next_deadline(next_refresh, REFRESH)
                    if now - started >= 2:
                        delay, problem = 0.25, None
                time.sleep(max(0, min(next_refresh, next_sample) - time.monotonic()))
        except OSError as err:
            if once:
                raise
            limit = 30.0 if isinstance(err, MissingPanel) else 3.0
            if str(err) != problem:
                delay = min(delay, limit)
                problem = str(err)
                print(f"Display: {problem}. Retrying.", flush=True)
        except (KeyboardInterrupt, SystemExit):
            if h is not None:
                try:
                    write(h, frame(None, None))
                except OSError:
                    pass
            return
        finally:
            if h is not None:
                release(h, 0)
                close(h)
        time.sleep(delay)
        delay = min(limit, delay * 2)


def valid_sensor(choice, cpu):
    location = rf"(?:{PCI_ID}|coretemp\.[0-9]+|platform)"
    kinds = ({"k10temp": r"tdie|tctl|tccd[0-9]+",
              "coretemp": r"package-id-[0-9]+|core-[0-9]+"}
             if cpu else {"amdgpu": r"edge|temp1", "i915": r"gpu|package|temp1",
                          "xe": r"gpu|package|pkg|temp[12]"})
    return any(re.fullmatch(rf"hwmon:{driver}:{location}:(?:{label})", choice)
               for driver, label in kinds.items())


def valid_gpu(choice):
    return (choice in {"auto", "none"} or valid_sensor(choice, False)
            or bool(re.fullmatch(rf"nvidia:(?:[0-9]{{1,5}}|{UUID})|pci:{PCI_ID}", choice)))


def config_path(system):
    if system:
        return SYSTEM_DIR / "config.toml"
    base = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not base.is_absolute():
        base = Path.home() / ".config"
    return base / "antec-flux-temp" / "config.toml"


def valid_interval(seconds):
    return type(seconds) in (float, int) and REFRESH <= seconds <= 60


def load_config(system=False):
    path = config_path(system)
    settings = {"cpu": "auto", "gpu": "auto", "sample_interval": 2.0}
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except FileNotFoundError:
        return settings
    unknown = data.keys() - settings.keys()
    if unknown:
        raise ValueError(f"unknown setting: {sorted(unknown)[0]}")
    settings.update(data)
    for key in ("cpu", "gpu"):
        if not isinstance(settings[key], str):
            raise ValueError(f"{key} must be a quoted selector")
        settings[key] = settings[key].lower()
    if settings["cpu"] != "auto" and not valid_sensor(settings["cpu"], True):
        raise ValueError("invalid cpu selector, see --list-sensors")
    if not valid_gpu(settings["gpu"]):
        raise ValueError("invalid gpu selector, see --list-sensors")
    if not valid_interval(settings["sample_interval"]):
        raise ValueError("sample_interval must be a number from 0.5 to 60 seconds")
    return settings


def inventory():
    discover()
    sensors = []
    for kind, entries in channels.items():
        for sensor in entries:
            sensors.append(dict(kind="gpu" if kind == "gpu" else "cpu",
                                selector=sensor.selector, label=sensor.label or sensor.path.name,
                                millidegrees=temperature(sensor.path), automatic=kind != "manual"))
    for selector, index, value in nvidia_cards(inventory=True):
        sensors.append(dict(kind="gpu", selector=selector, label=f"NVIDIA {index}",
                            millidegrees=value, automatic=True))
    keys = [s["selector"] for s in sensors]
    for sensor in sensors:
        sensor["unique"] = keys.count(sensor["selector"]) == 1
    return sorted(sensors, key=lambda s: (s["kind"], s["selector"]))


def describe(sensor):
    value = sensor["millidegrees"]
    reading = f"{value} m°C" if value is not None else "unavailable"
    suffix = " (manual only)" if not sensor["automatic"] else ""
    if not sensor["unique"]:
        suffix += " (ambiguous)"
    return f"{sensor['selector']}  {sensor['label']}  {reading}{suffix}"


def list_sensors(as_json):
    sensors = inventory()
    if as_json:
        print(json.dumps({"sensors": sensors}))
    elif not sensors:
        print("No supported sensors found.")
    else:
        for sensor in sensors:
            print(sensor["kind"].upper(), describe(sensor))


def select_sensor(kind, sensors, current):
    options = {"auto": "auto"}
    if kind == "gpu":
        options["none"] = "none (leave GPU blank)"
    for sensor in sensors:
        if sensor["kind"] == kind and sensor["unique"]:
            options[sensor["selector"].lower()] = describe(sensor)
    if current not in options:
        options[current] = current + " (configured)"
    choices = list(options)
    for i, label in enumerate(options.values(), 1):
        print(f"  {i}. {label}")
    while True:
        response = input(f"{kind.upper()} [{choices.index(current) + 1}]: ").strip()
        if not response:
            return current
        if response in map(str, range(1, len(choices) + 1)):
            return choices[int(response) - 1]
        print("Choose a listed number or press Enter to keep the current choice.")


def configure(system, settings):
    path = config_path(system)
    print(f"Configuring {path}")
    if not system and "ANTEC_GPU" in os.environ:
        print("ANTEC_GPU overrides the saved GPU in this environment.")
    sensors = inventory()
    cpu_id = select_sensor("cpu", sensors, settings["cpu"])
    gpu_id = select_sensor("gpu", sensors, settings["gpu"])
    seconds = settings["sample_interval"]
    while True:
        response = input(f"Sensor interval in seconds [{seconds}]: ").strip()
        if not response:
            break
        try:
            if valid_interval(float(response)):
                seconds = float(response)
                break
        except ValueError:
            pass
        print("Enter a number between 0.5 and 60.")
    # Only validated selectors and numeric values are written.
    body = f'cpu = "{cpu_id}"\ngpu = "{gpu_id}"\nsample_interval = {seconds}\n'
    print(body, end="")
    if input("Save these settings? [y/N] ").strip().lower() not in ("y", "yes"):
        print("No changes made.")
        return
    path.parent.mkdir(mode=0o755 if system else 0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(body)
            tmp.flush()
            os.fchmod(tmp.fileno(), 0o644 if system else 0o600)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    print(f"Saved {path}. Restart the service to apply changes.")


def service_status(scope):
    try:
        result = subprocess.run(["/usr/bin/systemctl", "--" + scope, "is-active",
                                 "antec-flux-temp.service"], timeout=3, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def usb_status():
    matches = panels()
    status = {"id": "2022:0522", "count": len(matches), "read_write": False}
    if len(matches) == 1:
        dev = matches[0]
        ep = dev.with_name(dev.name + ":1.0") / "ep_03"
        status.update(revision=read(dev / "bcdDevice"), endpoint="03",
                      direction=read(ep / "direction"), type=read(ep / "type"))
    try:
        bus, num = address()
        node = f"/dev/bus/usb/{bus:03d}/{num:03d}"
        status.update(node=node, read_write=os.access(node, os.R_OK | os.W_OK))
        if not status["read_write"]:
            status["error"] = "No read/write access for invoking user"
    except OSError as err:
        status["error"] = str(err)
    return status


def doctor(system, as_json):
    try:
        os_name = platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, AttributeError, KeyError):
        os_name = platform.system()
    a, b = cpu(), gpu()
    usb_info = usb_status()
    result = {
        "version": VERSION, "os": os_name, "kernel": platform.release(),
        "service_mode": "system" if (SYSTEM_DIR / "system-mode").exists() else "user",
        "services": {scope: service_status(scope) for scope in ("user", "system")},
        "config": "system" if system else "user", "sample_interval": SAMPLE_INTERVAL,
        "ANTEC_GPU": not system and "ANTEC_GPU" in os.environ,
        "cpu": dict(selector=CPU, source=cpu_source, millidegrees=a),
        "gpu": dict(selector=GPU, source=gpu_source, millidegrees=b),
        "usb": usb_info,
    }
    if as_json:
        print(json.dumps(result))
    else:
        print(f"antec-flux-temp {VERSION} on {os_name}, kernel {result['kernel']}")
        print(f"Service mode: {result['service_mode']}", *[
            f"{scope}={state}" for scope, state in result["services"].items()])
        print(f"Config: {config_path(system)}, interval {SAMPLE_INTERVAL} s",
              "(ANTEC_GPU override)" if result["ANTEC_GPU"] else "")
        for kind in ("cpu", "gpu"):
            reading = result[kind]
            print(f"{kind.upper()} ({reading['selector']}): {reading['millidegrees']} m°C",
                  f"source={reading['source']}")
        print("USB:", *(f"{key}={value}" for key, value in usb_info.items()))
    return int("error" in usb_info or a is None or (GPU != "none" and b is None))


def stop(*args):
    raise SystemExit


def drive(once):
    # Shared across user and system instances, released on crash. libusb's
    # interface claim also protects against copies launched from other paths.
    fd = os.open(Path(__file__).resolve().parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            raise OSError("another antec-flux-temp instance is running") from err
        if start(None):
            raise OSError("libusb init")
        try:
            signal.signal(signal.SIGTERM, stop)
            display(once)
        finally:
            finish(None)
    finally:
        os.close(fd)


def config_scope(args, parser):
    """Select the active config before opening a file or locking the display."""
    active = (SYSTEM_DIR / "system-mode").exists()
    if args.doctor or args.check:
        return args.system or active
    uid = os.geteuid()
    if args.configure or args.reset_config:
        option = "--configure" if args.configure else "--reset-config"
        if (active and not args.system) or (args.system and uid != 0):
            parser.error(f"for system settings run sudo antec-flux-temp {option} --system")
        if not args.system and uid == 0:
            parser.error(f"run antec-flux-temp {option} as your desktop user without sudo, "
                         "or add --system for system settings")
        return args.system
    if active and not args.system:
        parser.error("system mode is active, use --doctor or stop the system service "
                     "before running sudo antec-flux-temp --once --system")
    if args.system and not (uid == 0 and args.once):
        try:
            account = pwd.getpwnam("antec-flux-temp")
        except KeyError:
            parser.error("missing antec-flux-temp service account")
        if not uid or uid != account.pw_uid:
            parser.error("--system display requires the antec-flux-temp service account "
                         "or root with --once")
    return args.system


def run(argv=None):
    global CPU, GPU, SAMPLE_INTERVAL
    parser = argparse.ArgumentParser(
        prog="antec-flux-temp", allow_abbrev=False,
        description="Show CPU and GPU temperatures on an Antec FLUX Pro display.",
        epilog="Without options, update continuously in user mode. "
               "ANTEC_GPU overrides only the user GPU selector.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="print sensor values and frame bytes without accessing USB")
    mode.add_argument("--once", action="store_true",
                      help="send a single frame to the panel and exit")
    mode.add_argument("--doctor", action="store_true",
                      help="inspect services, sensors and USB without opening the panel")
    mode.add_argument("--list-sensors", action="store_true",
                      help="list supported sensor selectors and readings")
    mode.add_argument("--configure", action="store_true",
                      help="choose sensors and sampling interval interactively")
    mode.add_argument("--reset-config", action="store_true",
                      help="remove the selected configuration file")
    mode.add_argument("--service-mode", choices=("user", "system"),
                      help="switch between login and boot service (requires root)")
    parser.add_argument("--json", action="store_true", help="JSON for --doctor or --list-sensors")
    parser.add_argument("--system", action="store_true", help="use system configuration in /etc")
    args = parser.parse_args(argv)
    if args.json and not (args.doctor or args.list_sensors):
        parser.error("--json requires --doctor or --list-sensors")
    if args.system and args.service_mode:
        parser.error("--system cannot be combined with --service-mode")
    system = args.system or args.service_mode == "system"
    try:
        if args.service_mode:
            if args.service_mode == "system" and os.geteuid() == 0:
                load_config(system=True)
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            sys.dont_write_bytecode = True
            from service_mode import switch_mode
            return switch_mode(args.service_mode)
        if args.list_sensors:
            list_sensors(args.json)
            return 0
        system = config_scope(args, parser)
        if args.reset_config:
            path = config_path(system)
            path.unlink(missing_ok=True)
            print(f"Reset {path}. Restart the service to apply changes.")
            return 0
        settings = load_config(system)
        if args.configure:
            configure(system, settings)
            return 0
        CPU = settings["cpu"]
        GPU = settings["gpu"] if system else os.environ.get("ANTEC_GPU", settings["gpu"]).lower()
        SAMPLE_INTERVAL = settings["sample_interval"]
        if not valid_gpu(GPU):
            raise ValueError("invalid ANTEC_GPU, see --list-sensors")
        if args.doctor:
            return doctor(system, args.json)
        if args.check:
            a, b = cpu(), gpu()
            print(f"CPU={a} m°C GPU={b} m°C source={gpu_source}",
                  frame(a, b).hex(" "))
            return int(a is None and b is None)
        drive(args.once)
    except (EOFError, KeyboardInterrupt):
        print("Cancelled.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as err:
        status = 2 if isinstance(err, ValueError) else 1
        if args.json:
            print(json.dumps({"error": str(err)}))
            return status
        if status == 2:
            parser.error(f"{config_path(system)}: {err}")
        print(f"antec-flux-temp: {err}", file=sys.stderr)
        return status
    finally:
        reset_nvml()
    return 0


if __name__ == "__main__":
    sys.exit(run())
