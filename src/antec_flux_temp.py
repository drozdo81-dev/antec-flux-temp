#!/usr/bin/python3
"""Antec FLUX Pro 2022:0522 rev. 0006. Read temperatures only."""
import ctypes as c
from pathlib import Path
import time, sys, signal, os

P, I, U = c.c_void_p, c.c_int, c.c_uint
def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.argtypes, f.restype = args, result
    return f

try:
    nv = c.CDLL("libnvidia-ml.so.1")
    init = bind(nv, "nvmlInit_v2", I)
    get_gpu = bind(nv, "nvmlDeviceGetHandleByIndex_v2", I, U, c.POINTER(P))
    get_temp = bind(nv, "nvmlDeviceGetTemperature", I, P, U, c.POINTER(U))
except (OSError, AttributeError):
    nv = None
ready = False

def nvidia():
    global ready
    if nv is None:
        return
    if not ready:
        ready = init() == 0
    h, t = P(), U()
    if ready and not get_gpu(0, c.byref(h)) and not get_temp(h, 0, c.byref(t)):
        return t.value * 1000

HWMON = Path("/sys/class/hwmon")


def read(path):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        return ""


def sensors(names):
    for dev in sorted(HWMON.glob("hwmon*")):
        driver = read(dev / "name")
        if driver not in names:
            continue
        for path in sorted(dev.glob("temp*_input")):
            try:
                value = int(read(path))
            except ValueError:
                continue
            if 0 <= value <= 125000:
                label = read(path.with_name(path.name.replace("_input", "_label")))
                yield driver, path.name, label.lower(), value


def cpu():
    packages, cores = [], []
    for driver, _, label, value in sensors({"k10temp", "coretemp"}):
        if driver == "k10temp" and label == "tctl":
            packages.append(value)
        elif driver == "coretemp" and label.startswith("package id "):
            packages.append(value)
        elif label.startswith("core ") or label == "tdie":
            cores.append(value)
    return max(packages or cores, default=None)


def gpu():
    value = nvidia()
    if value is not None and 0 <= value <= 125000:
        return value
    readings = []
    for driver, path, label, value in sensors({"amdgpu", "xe", "i915"}):
        if driver == "amdgpu":
            if label == "edge" or (not label and path == "temp1_input"):
                readings.append(value)
        elif label in {"gpu", "package"} or (
            not label and (path == "temp1_input" or
                           (driver == "xe" and path == "temp2_input"))
        ):
            readings.append(value)
    return max(readings, default=None)


def digits(t):
    if t is None or not 0 <= t <= 125000:
        return bytes([238])*3
    return bytes(map(int, f"{min(999,(t+50)//100):03d}"))

def frame(a,b):
    data = bytes.fromhex("55 aa 01 01 06") + digits(a) + digits(b)
    return data + bytes([sum(data) % 256])

usb = c.CDLL("libusb-1.0.so.0")
start = bind(usb,"libusb_init",I,P)
opening = bind(usb,"libusb_open_device_with_vid_pid",P,P,c.c_ushort,c.c_ushort)
claim = bind(usb,"libusb_claim_interface",I,P,I)
send = bind(usb,"libusb_interrupt_transfer",I,P,c.c_ubyte,c.c_char_p,I,c.POINTER(I),U)
release = bind(usb,"libusb_release_interface",I,P,I)
close = bind(usb,"libusb_close",None,P)

def connect():
    matches = []
    for d in Path("/sys/bus/usb/devices").glob("*/idVendor"):
        try:
            if d.read_text().strip()=="2022" and (d.parent/"idProduct").read_text().strip()=="0522":
                matches.append(d.parent)
        except OSError:
            continue
    if len(matches)!=1:
        raise OSError("Expected one display")
    dev = matches[0]
    ep = dev.with_name(dev.name+":1.0")/"ep_03"
    if (dev/"bcdDevice").read_text().strip()!="0006" or (ep/"direction").read_text().strip()!="out" or (ep/"type").read_text().strip()!="Interrupt":
        raise OSError("Unexpected USB descriptor")
    bus = int((dev/"busnum").read_text())
    num = int((dev/"devnum").read_text())
    node = f"/dev/bus/usb/{bus:03d}/{num:03d}"
    if not os.access(node, os.R_OK | os.W_OK):
        raise PermissionError("Waiting for session access to display")
    h = opening(None,0x2022,0x0522)
    if not h:
        raise OSError("Cannot open USB, check uaccess")
    err = claim(h,0)
    if err:
        close(h)
        raise OSError(f"claim: {err}")
    return h

def write(h,data):
    n = I()
    err = send(h,3,data,len(data),c.byref(n),1000)
    if err or n.value!=len(data):
        raise OSError(f"USB error {err}, transferred {n.value}")

def run():
    assert frame(24000,16000)==bytes.fromhex("55 aa 01 01 06 02 04 00 01 06 00 14")
    assert digits(216000)==bytes([238])*3 and digits(29950)==bytes([3,0,0])
    if "--check" in sys.argv:
        a,b = cpu(),gpu()
        print(a,b,frame(a,b).hex(" "))
        return
    if start(None):
        raise OSError("libusb init")
    def stop(*args):
        raise SystemExit
    signal.signal(signal.SIGTERM,stop)
    once = "--once" in sys.argv
    delay = 0.25
    problem = None
    while True:
        h = None
        try:
            h = connect()
            last = None
            while True:
                a,b = cpu(),gpu()
                payload = frame(a,b)
                write(h,payload)
                state = (a is None,b is None)
                if state != last:
                    print(f"USB OK 12 bytes, CPU {a} m°C, GPU {b} m°C",flush=True)
                    last = state
                if once:
                    return
                # Four sends per sample keep the panel lit between readings.
                for _ in range(3):
                    time.sleep(0.5)
                    write(h,payload)
                time.sleep(0.5)
                delay, problem = 0.25, None
        except OSError as err:
            if once:
                raise
            if str(err) != problem:
                problem = str(err)
                print(f"Display: {problem}. Retrying.",flush=True)
        except (KeyboardInterrupt,SystemExit):
            if h is not None:
                try:
                    write(h,frame(None,None))
                except OSError:
                    pass
            return
        finally:
            if h is not None:
                release(h,0)
                close(h)
        # Session ACLs can arrive after login. Re-enumerate after suspend, too.
        time.sleep(delay)
        delay = min(3.0, delay * 2)

if __name__=="__main__":
    run()
