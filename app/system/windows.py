"""Windows. The measurements are in app/services/host.py, the credential store in app/security/credentials.py."""

import ntpath
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.system.base import System


class Windows(System):
    name, guide_os = "Windows", "windows"
    vault, scheduler = "Windows Credential Manager", "Windows Task Scheduler"
    fonts = ["Segoe UI", "Khmer UI", "Leelawadee UI"]
    mono = ["Cascadia Mono", "Consolas", "Khmer UI"]
    sep, shell = "\\", "powershell"

    # ---- files
    def data_root(self) -> Path:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "TUFU-DEV" / "TUFU DB Tools"

    def open_path(self, path: str):
        os.startfile(path)   # noqa: S606 - Explorer or the program for this kind of file

    def example(self, *parts: str) -> str:
        return ntpath.join("C:\\", *parts)

    def is_folder(self, source: str) -> bool:
        return bool(re.match(r"^[A-Za-z]:[\\/]", source or ""))

    def key(self, path: str) -> str:
        return ntpath.normcase(ntpath.normpath(path)).rstrip("\\")

    def canonical(self, path: str) -> str:
        """Links, junctions, SUBST drives, short names, slashes and letter case are resolved."""
        try:
            path = os.path.realpath(path)
        except OSError:
            path = os.path.abspath(path)
        return self.key(path[4:] if path.startswith("\\\\?\\") else path)

    def is_root(self, path: str) -> bool:
        return len(self.key(path)) <= 2

    def local_folder(self, source: str) -> str:
        """Docker Desktop reports 'C:\\data', 'C:/data', '/run/desktop/mnt/host/c/data', '/host_mnt/c/data', '/mnt/c/data' or '/c/data'."""
        s = (source or "").strip().replace("\\", "/")
        if re.match(r"^[a-zA-Z]:(/|$)", s):
            return ntpath.normpath(s)
        m = re.match(r"^(?:/run/desktop/mnt/host|/host_mnt|/mnt/host|/mnt|/mnt/wsl/docker-desktop-bind-mounts/[^/]+)?/([a-zA-Z])(/.*)?$", s)
        return ntpath.normpath(f"{m.group(1).upper()}:{m.group(2) or '/'}") if m else ""

    def normal(self, path: str) -> str:
        return ntpath.normpath(path)

    def usable(self, folder: Path) -> str:
        if not folder.is_absolute() or str(folder).startswith("\\\\"):
            return "Use a full path on a local drive, for example C:\\Oracle12cData\\dpdump."
        return "" if Path(folder.anchor).exists() else f"Drive {folder.anchor} does not exist."

    def disk_of(self, folder: Path) -> Path:
        return Path(Path(folder).anchor)

    # ---- Docker
    def docker_desktop(self) -> Optional[Path]:
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), os.environ.get("LOCALAPPDATA")):
            if root:
                for sub in ("Docker/Docker", "Programs/DockerDesktop"):
                    exe = Path(root) / sub / "Docker Desktop.exe"
                    if exe.exists():
                        return exe
        return None

    def docker_settings(self) -> Optional[Path]:
        return Path(os.environ["APPDATA"]) / "Docker" / "settings-store.json" if os.environ.get("APPDATA") else None

    # ---- processes
    @property
    def hidden(self) -> Dict[str, Any]:
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}

    def process_name(self, pid: int) -> str:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=15, **self.hidden).stdout.lower()
        return out if f'"{int(pid)}"' in out else ""

    def console(self, args: List[str]):
        subprocess.Popen(["cmd.exe", "/k", *args], creationflags=subprocess.CREATE_NEW_CONSOLE)

    def lock(self, f) -> None:
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)

    def unlock(self, f) -> None:
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def prepare(self, app_id: str = ""):
        """One group and icon in the taskbar."""
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except (AttributeError, OSError):
            pass

    def mark_running(self) -> Any:
        """The installers look for this name, so they never replace or close the program during a backup."""
        import ctypes
        try:
            return ctypes.windll.kernel32.CreateMutexW(None, False, "TUFU-DB-Tools-running")
        except (AttributeError, OSError):
            return None

    # ---- the rest
    def host_api(self):
        from app.services.host import WindowsApi
        return WindowsApi()

    def credential_store(self):
        from app.security.credentials import WindowsStore
        return WindowsStore
