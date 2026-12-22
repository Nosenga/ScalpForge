"""Keep Windows from going to sleep while the bot loop runs.

Most "bot loop has not finished a check" warnings were the PC going into standby (Windows Event Log,
Kernel-Power 506/507): the whole process is frozen, so signals, stops on paper trades and time exits
are missed. This asks Windows not to idle-sleep while the loop thread lives. It does not stop sleep
when you close the lid or press the power button, and the screen may still turn off.
Opt out with SCALPFORGE_ALLOW_SLEEP=1.
"""
import os
import sys

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def _call(flags) -> bool:
    if sys.platform != "win32" or os.environ.get("SCALPFORGE_ALLOW_SLEEP") == "1":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(flags))
    except (AttributeError, OSError):
        return False


def hold() -> bool:
    """Call from the thread that should keep the PC awake; lasts until release() or the thread ends."""
    return _call(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)


def release() -> bool:
    return _call(ES_CONTINUOUS)
