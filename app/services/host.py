"""What this computer has. The Windows calls are here, those of macOS in app/system/macos.py. None means 'could not be measured'."""

import ctypes
import os
import sys
from typing import Any, Dict, Optional, Set, Tuple

from app import system
from app.system.base import HostApi

_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


class _Memory(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "avail", "totalPage", "availPage", "totalVirt", "availVirt", "ext")]


class WindowsApi(HostApi):
    """The real calls. Each one returns None (or False) instead of failing."""

    @staticmethod
    def memory() -> Optional[Tuple[int, int, int]]:
        """(total bytes, free bytes, percent used)"""
        try:
            m = _Memory()
            m.dwLength = ctypes.sizeof(_Memory)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) and m.total:
                return m.total, m.avail, m.dwMemoryLoad
        except (AttributeError, OSError):
            pass
        return None

    @staticmethod
    def cpu_times() -> Optional[Tuple[int, int]]:
        """(idle, total) since the computer started"""
        try:
            idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
            if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return idle.value, kernel.value + user.value
        except (AttributeError, OSError):
            pass
        return None

    @staticmethod
    def listening_ports() -> Optional[Set[int]]:
        """TCP ports on which any program listens, IPv4 and IPv6."""
        ports: Set[int] = set()
        try:
            call = ctypes.windll.iphlpapi.GetExtendedTcpTable
            for family, row, at in ((2, 24, 8), (23, 56, 20)):      # AF_INET, AF_INET6: size of a row, offset of the local port
                size = ctypes.c_ulong(0)
                call(None, ctypes.byref(size), False, family, 3, 0)     # 3 = TCP_TABLE_OWNER_PID_LISTENER
                for _ in range(4):
                    buf = ctypes.create_string_buffer(size.value + 1024)
                    size.value = len(buf)
                    code = call(buf, ctypes.byref(size), False, family, 3, 0)
                    if code != 122:     # the table grew meanwhile
                        break
                if code:
                    return None
                raw = buf.raw
                for i in range(int.from_bytes(raw[:4], "little")):
                    ports.add(int.from_bytes(raw[4 + i * row + at:4 + i * row + at + 2], "big"))
            return ports
        except (AttributeError, OSError):
            return None

    @staticmethod
    def remote_session() -> bool:
        try:
            return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))   # SM_REMOTESESSION
        except (AttributeError, OSError):
            return False

    @staticmethod
    def animations() -> bool:
        """The Windows setting 'Animation effects'."""
        try:
            on = ctypes.c_int(1)
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)   # SPI_GETCLIENTAREAANIMATION
            return bool(on.value)
        except (AttributeError, OSError):
            return True

    @staticmethod
    def registry(path: str, name: str) -> Any:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except (ImportError, OSError):
            return None

    def transparency(self) -> bool:
        return self.registry(_PERSONALIZE, "EnableTransparency") != 0

    def dark(self) -> bool:
        return self.registry(_PERSONALIZE, "AppsUseLightTheme") == 0

    @staticmethod
    def build() -> int:
        try:
            return sys.getwindowsversion().build
        except AttributeError:
            return 0


api = system.current.host_api()


def host_resources() -> Dict[str, Optional[int]]:
    """Physical memory in bytes and CPU count, measured on this computer."""
    m = api.memory()
    total, free, percent = m if m else (None, None, None)
    return {"ram_total": total, "ram_free": free, "ram_percent": percent, "cpus": os.cpu_count() or 1}


class CpuMeter:
    """Whole-computer CPU use between two calls."""
    def __init__(self):
        self._last = api.cpu_times()

    def percent(self) -> Optional[float]:
        now, last = api.cpu_times(), self._last
        if now is None or last is None:
            self._last = now
            return None
        idle, total = now[0] - last[0], now[1] - last[1]
        if total <= 0:
            return None
        self._last = now
        return max(0.0, min(100.0, 100.0 * (total - idle) / total))


def graphics() -> Dict[str, Any]:
    """What decides how much visual effect this computer should get."""
    m = api.memory()
    return {"build": api.build(), "modern": api.build() >= 22000 or system.current.menu_bar, "native_backdrop": api.build() >= 22621,
            "remote": api.remote_session(), "ram_total": m[0] if m else None,
            "transparency": api.transparency(), "animations": api.animations()}


def system_uses_dark() -> bool:
    return api.dark()
