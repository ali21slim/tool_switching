"""Keep the Windows host awake and reject interrupted timing measurements."""

from contextlib import contextmanager
import ctypes
import os
import time

MAX_WATCHDOG_OVERRUN = 1.0
TIMING_ATTEMPTS = 3


def awake_seconds():
    if os.name != "nt":
        return time.monotonic()
    value = ctypes.c_ulonglong()
    api = ctypes.windll.kernel32.QueryUnbiasedInterruptTime
    if not api(ctypes.byref(value)):
        raise ctypes.WinError()
    return value.value / 10_000_000


@contextmanager
def keep_awake():
    if os.name != "nt":
        yield
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    api = kernel.SetThreadExecutionState
    api.argtypes = (ctypes.c_uint,)
    api.restype = ctypes.c_uint
    previous = api(0x80000003)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
    if not previous:
        raise ctypes.WinError(ctypes.get_last_error())
    class ReasonContext(ctypes.Structure):
        # The detailed-reason union member determines the structure size,
        # even though this request uses the simple string member.
        class Detailed(ctypes.Structure):
            _fields_ = (("module", ctypes.c_void_p), ("id", ctypes.c_ulong),
                        ("count", ctypes.c_ulong), ("strings", ctypes.c_void_p))

        class Reason(ctypes.Union):
            pass

        Reason._fields_ = (("simple", ctypes.c_wchar_p), ("detailed", Detailed))
        _fields_ = (("version", ctypes.c_ulong), ("flags", ctypes.c_ulong), ("reason", Reason))

    create = kernel.PowerCreateRequest
    create.argtypes = (ctypes.POINTER(ReasonContext),)
    create.restype = ctypes.c_void_p
    set_request = kernel.PowerSetRequest
    clear_request = kernel.PowerClearRequest
    close = kernel.CloseHandle
    for operation in (set_request, clear_request):
        operation.argtypes = (ctypes.c_void_p, ctypes.c_int)
    close.argtypes = (ctypes.c_void_p,)
    request = None
    active = []
    try:
        reason = ReasonContext(0, 1)
        reason.reason.simple = "Deployment-aware PI V1 isolated solver timings"
        request = create(ctypes.byref(reason))
        if request and request != ctypes.c_void_p(-1).value:
            for mode in (0, 1, 3):  # DisplayRequired, SystemRequired and ExecutionRequired.
                if set_request(request, mode):
                    active.append(mode)
            if not active:
                print("Additional Windows power request unavailable. Thread awake lease active.", flush=True)
        else:
            request = None
            print("Additional Windows power request unavailable. Thread awake lease active.", flush=True)
        yield
    finally:
        if request:
            for mode in active:
                clear_request(request, mode)
            close(request)
        api(previous | 0x80000000)


def timing_fault(diagnostics):
    wall = diagnostics["wall_seconds"]
    cap = diagnostics["process_cap"]
    if wall > cap + MAX_WATCHDOG_OVERRUN:
        return "watchdog_elapsed_above_cap"
    awake = diagnostics.get("awake_seconds")
    if awake is not None and wall - awake > MAX_WATCHDOG_OVERRUN:
        return "wall_clock_exceeded_awake_clock"
    return None
