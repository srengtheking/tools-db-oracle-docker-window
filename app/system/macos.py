"""macOS on Intel and Apple Silicon: Finder, Application Support, Keychain, launchd and Docker Desktop for Mac."""

import ctypes
import ctypes.util
import os
import plistlib
import posixpath
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.system.base import HostApi, System, run


class MacApi(HostApi):
    """Mach and sysctl calls. Nothing is started for a value that is read often."""

    def __init__(self):
        self._lib = None

    @property
    def lib(self):
        if self._lib is None:
            self._lib = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
            self._lib.mach_host_self.restype = ctypes.c_uint
        return self._lib

    def _statistics(self, call: str, kind: int, count: int) -> Optional[List[int]]:
        data, size = (ctypes.c_uint32 * count)(), ctypes.c_uint(count)
        fn = getattr(self.lib, call)
        fn.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
        return list(data) if fn(self.lib.mach_host_self(), kind, ctypes.byref(data), ctypes.byref(size)) == 0 else None

    def memory(self) -> Optional[Tuple[int, int, int]]:
        try:
            total, size = ctypes.c_uint64(0), ctypes.c_size_t(8)
            if self.lib.sysctlbyname(b"hw.memsize", ctypes.byref(total), ctypes.byref(size), None, ctypes.c_size_t(0)) or not total.value:
                return None
            v = self._statistics("host_statistics64", 4, 38)      # HOST_VM_INFO64: free, active, inactive, wired, ...
            if not v:
                return None
            free = min(total.value, (v[0] + v[2]) * os.sysconf("SC_PAGE_SIZE"))     # inactive pages are given away at once
            return total.value, free, round(100 * (total.value - free) / total.value)
        except (AttributeError, OSError, ValueError):
            return None

    def cpu_times(self) -> Optional[Tuple[int, int]]:
        try:
            v = self._statistics("host_statistics", 3, 4)          # HOST_CPU_LOAD_INFO: user, system, idle, nice
            return (v[2], sum(v)) if v else None
        except (AttributeError, OSError):
            return None

    def listening_ports(self) -> Optional[Set[int]]:
        return self.ports(run(["/usr/sbin/netstat", "-an", "-p", "tcp"]))

    @staticmethod
    def ports(text: str) -> Optional[Set[int]]:
        """Lines such as 'tcp4  0  0  127.0.0.1.1521  *.*  LISTEN'"""
        return {int(p) for p in re.findall(r"(?m)^tcp\S*\s+\d+\s+\d+\s+\S+\.(\d+)\s+\S+\s+LISTEN", text)} if text else None

    @staticmethod
    def _setting(domain: str, name: str) -> str:
        return run(["/usr/bin/defaults", "read", domain, name], 3).strip()

    def animations(self) -> bool:
        return self._setting("com.apple.universalaccess", "reduceMotion") != "1"

    def transparency(self) -> bool:
        return self._setting("com.apple.universalaccess", "reduceTransparency") != "1"

    def dark(self) -> bool:
        return self._setting("-g", "AppleInterfaceStyle") == "Dark"


LABEL = "com.tufu-dev.db-tools.backup."


class Launchd:
    """Scheduled backups as LaunchAgents of the user. They run while the user is signed in, and after waking up when the Mac slept."""

    def __init__(self, folder: Optional[Path] = None):
        self.folder = folder or Path.home() / "Library" / "LaunchAgents"

    def file(self, sid: str) -> Path:
        return self.folder / f"{LABEL}{sid}.plist"

    @staticmethod
    def when(s: Dict[str, Any]) -> List[Dict[str, int]]:
        """Days on which launchd starts the program. 'Every 3 days' is checked by the program itself: see scheduler.due()."""
        h, m = map(int, s["time"].split(":"))
        at = {"Hour": h, "Minute": m}
        if s["frequency"] == "WEEKLY":
            days = ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")
            return [{**at, "Weekday": i} for i, d in enumerate(days) if d in s["days"]]
        return [{**at, "Day": int(s["day_of_month"])}] if s["frequency"] == "MONTHLY" else [at]

    def definition(self, s: Dict[str, Any], command: List[str]) -> bytes:
        return plistlib.dumps({"Label": LABEL + s["id"], "ProgramArguments": command, "StartCalendarInterval": self.when(s), "RunAtLoad": False,
                               "ProcessType": "Background", "Disabled": not s["enabled"]})

    def _ctl(self, *args: str) -> Tuple[int, str]:
        try:
            p = subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True, errors="replace", timeout=30)
            return p.returncode, (p.stdout + p.stderr).strip()
        except subprocess.SubprocessError as e:
            return 1, str(e)

    @property
    def domain(self) -> str:
        return f"gui/{os.getuid()}"

    def register(self, s: Dict[str, Any], command: List[str]):
        if "/AppTranslocation/" in command[0] or command[0].startswith("/Volumes/"):
            raise OSError("Move TUFU DB Tools to the Applications folder first, and open it there. macOS could not start it at this place later.")
        self.folder.mkdir(parents=True, exist_ok=True)
        f = self.file(s["id"])
        part = f.with_suffix(".tmp")
        part.write_bytes(self.definition(s, command))
        self._ctl("bootout", f"{self.domain}/{LABEL}{s['id']}")       # an error only means that it was not loaded
        os.replace(part, f)
        if s["enabled"]:
            self._ctl("enable", f"{self.domain}/{LABEL}{s['id']}")
            code, out = self._ctl("bootstrap", self.domain, str(f))
            if code:
                raise OSError(f"launchd refused the schedule: {out}")

    def unregister(self, sid: str):
        self._ctl("bootout", f"{self.domain}/{LABEL}{sid}")
        self.file(sid).unlink(missing_ok=True)

    def tasks(self) -> Dict[str, Dict[str, Any]]:
        """The same form as scheduler.os_tasks() on Windows. launchd does not tell the next time."""
        out = {}
        for f in self.folder.glob(LABEL + "*.plist") if self.folder.is_dir() else ():
            try:
                d = plistlib.loads(f.read_bytes())
            except (OSError, ValueError, plistlib.InvalidFileException):
                continue
            code, text = self._ctl("print", f"{self.domain}/{d['Label']}")
            result = re.search(r"last exit code = (\S+)", text)
            off = bool(d.get("Disabled"))
            if off or code == 0:       # a file that launchd did not load does nothing: it counts as missing
                out[d["Label"][len(LABEL):]] = {"id": d["Label"][len(LABEL):], "state": "Disabled" if off else "Ready", "program": d["ProgramArguments"][0],
                                                "next": "", "last": "", "result": result.group(1) if result else ""}
        return out


_WORDS = (("Windows Credential Manager", "the macOS Keychain"), ("Windows Task Scheduler", "launchd (macOS)"), ("Repair Windows task", "Repair macOS task"), ("Windows task", "macOS task"),
          ("signed in to Windows", "signed in to macOS"), ("Windows Security > Firewall > Advanced settings", "System Settings > Network > Firewall"), ("Windows Firewall", "the macOS firewall"),
          ("Windows > Optional features", "Font Book"), ("Windows drive", "disk"), ("Windows folders", "Mac folders"), ("Windows folder", "Mac folder"), ("Windows Dump Folder", "Mac dump folder"),
          ("Windows dump folder", "Mac dump folder"), ("Windows paths", "Mac paths"), ("Windows port", "Mac port"), ("Recycle Bin", "Bin"), ("Explorer on", "Finder on"), ("the tray icon", "the menu bar icon"))
_KEEP = re.compile(r"Windows(?= containers|-1252|\.| Terminal)")


class MacOS(System):
    name, guide_os = "macOS", "macos"
    vault, scheduler = "macOS Keychain", "launchd"
    fonts = [".AppleSystemUIFont", "Helvetica Neue", "Khmer Sangam MN", "Khmer MN"]
    mono = ["Menlo", "Monaco", "Khmer Sangam MN"]
    menu_bar = True

    def __init__(self):
        self.tasks = Launchd()

    # ---- files
    def data_root(self) -> Path:
        return Path.home() / "Library" / "Application Support" / "TUFU-DEV" / "TUFU DB Tools"

    def open_path(self, path: str):
        subprocess.run(["/usr/bin/open", "--", str(path)], check=True, timeout=20, stdin=subprocess.DEVNULL)

    def key(self, path: str) -> str:
        """The disk of a Mac normally ignores the letter case, so /Users/Me and /users/me are one folder."""
        p = posixpath.normpath(path or "/").casefold()
        return re.sub(r"^/private(?=/(tmp|var|etc)(/|$))", "", p)

    def is_root(self, path: str) -> bool:
        p = self.key(path)
        return (p.count("/") < 2 or re.fullmatch(r"/(volumes|users)/[^/]+", p) is not None
                or re.match(r"/(system|library|usr|bin|sbin|private|applications|etc|dev|cores)(/|$)", p) is not None and not p.startswith("/usr/local/"))

    # ---- Docker
    def docker_places(self) -> List[str]:
        return ["/usr/local/bin", "/opt/homebrew/bin", str(Path.home() / ".docker" / "bin"), "/Applications/Docker.app/Contents/Resources/bin"]

    def docker_desktop(self) -> Optional[Path]:
        return next((p for p in (Path("/Applications/Docker.app"), Path.home() / "Applications" / "Docker.app") if p.exists()), None)

    def start_docker_desktop(self, program: Path):
        self.open_path(str(program))

    def docker_settings(self) -> Optional[Path]:
        return Path.home() / "Library" / "Group Containers" / "group.com.docker" / "settings-store.json"

    # ---- processes
    def console(self, args: List[str]):
        """Terminal opens a .command file. It holds no secret and deletes itself when it starts."""
        fd, name = tempfile.mkstemp(prefix="tufu-", suffix=".command")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"#!/bin/bash\nrm -f -- {shlex.quote(name)}\nexec {shlex.join(args)}\n")
        os.chmod(name, 0o700)
        self.open_path(name)

    # ---- the rest
    def machine(self) -> str:
        """The processor of the Mac, also when this program itself runs under Rosetta."""
        return "arm64" if super().machine() == "arm64" or run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"]).strip() == "1" else "amd64"

    def host_api(self) -> HostApi:
        return MacApi()

    def credential_store(self):
        from app.security.keychain import KeychainStore
        return KeychainStore

    def words(self, text: str) -> str:
        if not text or "Windows" not in text and "Recycle" not in text and "tray icon" not in text:
            return text
        for a, b in _WORDS:
            text = text.replace(a, b)
        kept: List[str] = []
        text = _KEEP.sub(lambda m: kept.append(m.group()) or "\x00", text)
        text = text.replace("Windows", "macOS")
        return text.replace("\x00", "Windows")
