"""The interface between the application and the operating system. These defaults fit POSIX systems."""

import os
import platform
import posixpath
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


def run(args: List[str], timeout: float = 10) -> str:
    """Output of a small system tool, or '' when it is missing or fails."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        return p.stdout if p.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


class HostApi:
    """Measurements. Each call returns None (or a harmless value) when something cannot be measured."""

    def memory(self) -> Optional[Tuple[int, int, int]]:
        """(total bytes, free bytes, percent used)"""
        return None

    def cpu_times(self) -> Optional[Tuple[int, int]]:
        """(idle, total) since the computer started"""
        return None

    def listening_ports(self) -> Optional[Set[int]]:
        return None

    def remote_session(self) -> bool:
        return False

    def animations(self) -> bool:
        return True

    def transparency(self) -> bool:
        return True

    def dark(self) -> bool:
        return False

    def build(self) -> int:
        """Build number of Windows, else 0"""
        return 0


class System:
    name = "Linux"
    guide_os = "macos"          # which instructions of the guide fit best
    vault = "this session only"
    scheduler = "no scheduler"
    fonts = ["Noto Sans", "Noto Sans Khmer"]
    mono = ["DejaVu Sans Mono", "Noto Sans Khmer"]
    shell = "bash"
    menu_bar = False            # the menu of the application is at the top of the screen
    sep = "/"
    tasks: Any = None           # an object with register, unregister and tasks, when the system is not Windows

    # ---- files
    def data_root(self) -> Path:
        return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "TUFU-DEV" / "TUFU DB Tools"

    def open_path(self, path: str):
        subprocess.Popen(["xdg-open", str(path)], stdin=subprocess.DEVNULL)

    def example(self, *parts: str) -> str:
        """A path that looks right on this system, for hints and suggestions."""
        return posixpath.join(str(Path.home()).replace("\\", "/"), *parts)

    def dump_folder(self, container: str) -> str:
        return self.example("OracleData", container, "dpdump")

    def is_folder(self, source: str) -> bool:
        """True for a folder of this computer, False for the name of a Docker volume."""
        return bool(source) and source.startswith("/")

    def key(self, path: str) -> str:
        """One spelling of a path for comparing. Links are not followed: see canonical()."""
        return posixpath.normpath(path or "/")

    def canonical(self, path: str) -> str:
        """One spelling for one folder, with links resolved."""
        try:
            return self.key(os.path.realpath(path))
        except OSError:
            return self.key(os.path.abspath(path))

    def inside(self, a: str, b: str) -> bool:
        """a is b or below it. Both come from key() or canonical()."""
        return a == b or a.startswith(b.rstrip(self.sep) + self.sep)

    def is_root(self, path: str) -> bool:
        """A whole disk or a folder of the system or of all users: never a place for database files."""
        p = self.key(path)
        return p.count("/") < 2 or p in ("/usr/local", "/var/lib", self.key(str(Path.home())))

    def local_folder(self, source: str) -> str:
        """The folder on this computer behind a mount source as Docker reports it, or ''."""
        s = (source or "").strip()
        s = re.sub(r"^/host_mnt(?=/)", "", s)
        return posixpath.normpath(s) if s.startswith("/") else ""

    def normal(self, path: str) -> str:
        return posixpath.normpath(path)

    def usable(self, folder: Path) -> str:
        """Why this kind of path cannot be used, or ''."""
        return "" if folder.is_absolute() else f"Use a full path, for example {self.dump_folder('oracle12c')}."

    def disk_of(self, folder: Path) -> Path:
        """Something that exists on the same disk, to ask for free space."""
        folder = Path(folder)
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        return folder

    # ---- Docker
    def docker_places(self) -> List[str]:
        """Folders with the docker command that a program started by a double click does not know."""
        return []

    def docker_desktop(self) -> Optional[Path]:
        return None

    def start_docker_desktop(self, program: Path):
        subprocess.Popen([str(program)], close_fds=True)

    def docker_settings(self) -> Optional[Path]:
        """File in which Docker Desktop lists the shared folders."""
        return None

    # ---- processes
    @property
    def hidden(self) -> Dict[str, Any]:
        """Arguments for subprocess, so that no console window appears."""
        return {}

    def process_name(self, pid: int) -> str:
        """Command of a running process in small letters, or ''."""
        return run(["ps", "-p", str(int(pid)), "-o", "command="]).strip().lower()

    def console(self, args: List[str]):
        raise OSError("A terminal window cannot be opened on this system. Use the command in your own terminal: " + " ".join(args))

    def lock(self, f) -> None:
        """Lock an open file for this process, or raise OSError at once. The system releases it when the process ends."""
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def unlock(self, f) -> None:
        import fcntl
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)

    def prepare(self, app_id: str = ""):
        """Once at the start of the application."""
        have = os.environ.get("PATH", "").split(os.pathsep)
        more = [p for p in self.docker_places() if p not in have and os.path.isdir(p)]
        if more:
            os.environ["PATH"] = os.pathsep.join(have + more)

    def mark_running(self) -> Any:
        return None

    # ---- the rest
    def machine(self) -> str:
        """'amd64' or 'arm64', the way Docker writes it."""
        m = platform.machine().lower()
        return {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(m, m)

    def host_api(self) -> HostApi:
        return HostApi()

    def credential_store(self) -> Optional[Callable[[], Any]]:
        """Makes the store of this system, or None when there is no safe one."""
        return None

    def words(self, text: str) -> str:
        return text
