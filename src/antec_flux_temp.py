#!/usr/bin/python3 -I
"""Antec FLUX Pro 2022:0522 rev. 0006. Read temperatures only."""
import argparse
import ctypes as c
import os
from pathlib import Path
import signal
import sys
import time

VERSION = "1.1.2"
P, I, U = c.c_void_p, c.c_int, c.c_uint
HWMON = Path("/sys/class/hwmon")
USB_SYS = Path("/sys/bus/usb/devices")
GPU = os.environ.get("ANTEC_GPU", "auto").lower()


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

ready = False
nv_retry_at = 0
nv_delay = 2
gpu_source = None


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


def nvidia_sample():
    global ready, gpu_source
    if not ready:
        ready = init() == 0
    if not ready:
        return None
    count, handle, temp = U(), P(), U()
    if not get_count(c.byref(count)):
        indices = range(count.value) if GPU == "auto" else (int(GPU[7:]),)
        for index in indices:
            if index >= count.value or get_gpu(index, c.byref(handle)):
                continue
            if not get_temp(handle, 0, c.byref(temp)) and temp.value <= 125:
                gpu_source = f"nvidia:{index}"
                return temp.value * 1000
    return None


def read(path):
    try:
        return path.read_text().strip().lower()
    except (OSError, UnicodeError):
        return ""


def channel_kind(driver, name, label):
    if driver == "k10temp":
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


def discover():
    global rescan_at
    channels.clear()
    for dev in sorted(HWMON.glob("hwmon*")):
        try:
            dev = dev.resolve(strict=True)
        except OSError:
            continue
        driver = read(dev / "name")
        if driver not in {"k10temp", "coretemp", "amdgpu", "xe", "i915"}:
            continue
        for path in sorted(dev.glob("temp*_input")):
            label_file = path.with_name(path.name.replace("_input", "_label"))
            label = read(label_file)
            kind = channel_kind(driver, path.name, label)
            if not kind:
                continue
            if kind == "gpu" and GPU.startswith("pci:"):
                slot = next((name for name in reversed(dev.parts)
                             if name.count(":") == 2 and "." in name), None)
                if slot != GPU[4:]:
                    continue
            channels.setdefault(kind, []).append((path, driver, label_file, label))
    rescan_at = time.monotonic() + 60


def hottest(kind):
    # Revalidate cached paths after device changes. Scan only once per retry.
    for attempt in range(2):
        if time.monotonic() >= rescan_at:
            discover()
        best = None, None
        stale = False
        for path, driver, label_file, label in channels.get(kind, ()):
            if read(path.parent / "name") != driver or read(label_file) != label:
                stale = True
                continue
            try:
                value = int(read(path))
            except ValueError:
                # Suspended devices can keep their paths but return no reading.
                # Retry that channel next sample, without rescanning all devices.
                if not path.exists():
                    stale = True
                continue
            if 0 <= value <= 125000 and (best[0] is None or value > best[0]):
                best = value, f"{driver}:{path.parent.name}/{path.name}"
        if not stale or attempt:
            return best
        discover()


def cpu():
    value, _ = hottest("cpu")
    return hottest("fallback")[0] if value is None else value


def gpu():
    global gpu_source
    gpu_source = None
    if GPU == "none":
        return None
    if GPU == "auto" or GPU.startswith("nvidia:"):
        value = nvidia()
        if value is not None or GPU != "auto":
            return value
    value, gpu_source = hottest("gpu")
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


def address():
    matches = [p.parent for p in USB_SYS.glob("*/idVendor")
               if read(p) == "2022" and read(p.parent / "idProduct") == "0522"]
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
    state = a is None, b is None, gpu_source, over
    if state != last:
        print(f"USB OK 12 bytes, CPU {a} m°C, GPU {b} m°C, source {gpu_source}",
              flush=True)
        if over:
            print(f"Warning: {', '.join(over)} exceeds panel limit 99.9 °C",
                  file=sys.stderr, flush=True)
    return state


def display(once):
    delay = 0.25
    problem = None
    while True:
        h = None
        try:
            h = connect()
            last = None
            while True:
                a, b = cpu(), gpu()
                payload = frame(a, b)
                write(h, payload)
                last = report(a, b, last)
                if once:
                    return
                # Four sends per sample keep the panel lit between readings.
                for _ in range(3):
                    time.sleep(0.5)
                    write(h, payload)
                time.sleep(0.5)
                delay, problem = 0.25, None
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


def valid_gpu(choice):
    if choice in {"auto", "none"}:
        return True
    if choice.startswith("nvidia:"):
        return choice[7:].isascii() and choice[7:].isdigit() and len(choice) <= 12
    if choice.startswith("pci:"):
        import re
        return bool(re.fullmatch(r"pci:[0-9a-f]{4,8}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]", choice))
    return False


def stop(*args):
    raise SystemExit


def run(argv=None):
    parser = argparse.ArgumentParser(
        prog="antec-flux-temp", allow_abbrev=False,
        description="Show CPU and GPU temperatures on an Antec FLUX Pro display.",
        epilog="Without options, update continuously. Set ANTEC_GPU to auto, "
               "none, nvidia:N or pci:DDDD:BB:SS.F.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="print sensor values and frame bytes without accessing USB")
    mode.add_argument("--once", action="store_true",
                      help="send a single frame to the panel and exit")
    args = parser.parse_args(argv)
    if not valid_gpu(GPU):
        parser.error("invalid ANTEC_GPU (auto, none, nvidia:N, pci:DDDD:BB:SS.F)")
    try:
        if args.check:
            a, b = cpu(), gpu()
            print(f"CPU={a} m°C GPU={b} m°C source={gpu_source}",
                  frame(a, b).hex(" "))
            return int(a is None and b is None)
        if start(None):
            raise OSError("libusb init")
        try:
            signal.signal(signal.SIGTERM, stop)
            display(args.once)
        finally:
            finish(None)
    except OSError as err:
        print(f"antec-flux-temp: {err}", file=sys.stderr)
        return 1
    finally:
        reset_nvml()
    return 0


if __name__ == "__main__":
    sys.exit(run())
