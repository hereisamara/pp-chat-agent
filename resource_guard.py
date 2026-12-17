"""Read macOS resource signals; fail closed before expensive local inference."""
import ctypes
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import threading

ROOT = Path(__file__).parent
RUNTIME = ROOT / ".runtime"
STOP_FILE = RUNTIME / "resource_stop.json"
FAILURES = RUNTIME / "failure_streak.json"
_lock = threading.Lock()


class ResourceStop(Exception):
    pass


def thermal_state():
    if sys.platform != "darwin":
        return None
    try:
        ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        integer = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        process = send(objc.objc_getClass(b"NSProcessInfo"), objc.sel_registerName(b"processInfo"))
        return int(integer(process, objc.sel_registerName(b"thermalState")))
    except (OSError, AttributeError):
        return None


def snapshot():
    free = None
    try:
        result = subprocess.run(["/usr/bin/memory_pressure", "-Q"], capture_output=True, text=True, timeout=3)
        match = re.search(r"System-wide memory free percentage:\s*(\d+)%", result.stdout)
        if match:
            free = int(match.group(1))
    except (OSError, subprocess.TimeoutExpired):
        pass
    state = thermal_state()
    return {"at": time.time(), "disk_free_gib": round(shutil.disk_usage(ROOT).free / 1024**3, 2),
            "memory_free_percent": free, "thermal_state": state,
            "thermal_label": {0: "nominal", 1: "fair", 2: "serious", 3: "critical"}.get(state, "unknown")}


def unsafe_reason(status):
    if status["disk_free_gib"] < 8:
        return "Free disk space fell below the 8 GiB reserve"
    if status["memory_free_percent"] is None:
        return "Cannot verify system memory pressure"
    if status["memory_free_percent"] < 20:
        return "System available-memory indicator fell below 20 percent"
    if status["thermal_state"] is None:
        return "Cannot verify macOS thermal state"
    if status["thermal_state"] >= 1:
        return "macOS thermal state rose above nominal"
    return None


def check_resources(latch=True):
    if STOP_FILE.exists():
        raise ResourceStop("Resource stop is latched. Inspect .runtime/resource_stop.json before explicitly restarting.")
    status = snapshot()
    reason = unsafe_reason(status)
    if reason:
        if latch:
            RUNTIME.mkdir(exist_ok=True)
            STOP_FILE.write_text(json.dumps({"reason": reason, "resources": status}, indent=2) + "\n")
        raise ResourceStop(reason)
    return status


def record_failure(error):
    with _lock:
        RUNTIME.mkdir(exist_ok=True)
        previous = json.loads(FAILURES.read_text()) if FAILURES.exists() else {"count": 0}
        count = previous["count"] + 1
        FAILURES.write_text(json.dumps({"count": count, "last_error": error, "at": time.time()}, indent=2) + "\n")
        if count >= 3:
            STOP_FILE.write_text(json.dumps({"reason": "Three consecutive failed agent turns; automatic work stopped",
                "last_error": error, "at": time.time()}, indent=2) + "\n")


def record_success():
    with _lock:
        RUNTIME.mkdir(exist_ok=True)
        FAILURES.write_text(json.dumps({"count": 0, "at": time.time()}) + "\n")


if __name__ == "__main__":
    status = snapshot()
    print(json.dumps(dict(status, stop_reason=unsafe_reason(status)), indent=2))
