"""Docker operations for the management pages, on top of the existing DockerManager (Docker CLI)."""

import datetime
import ctypes
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.docker_manager import DockerManager
from app.logger import logger
from app.security.validate import container_name, image_ref
from app.utils import format_bytes


class DockerError(Exception):
    pass


def host_resources() -> Dict[str, int]:
    """Physical memory in bytes and CPU count, measured on this computer."""
    class MEM(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "totalPage", "availPage", "totalVirt", "availVirt", "ext")]
    m = MEM()
    m.dwLength = ctypes.sizeof(MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return {"ram_total": m.total, "ram_free": m.avail, "ram_percent": m.dwMemoryLoad, "cpus": os.cpu_count() or 1}


class CpuMeter:
    """Whole-computer CPU use between two calls."""
    def __init__(self):
        self._last = self._read()

    @staticmethod
    def _read():
        idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        return idle.value, kernel.value + user.value

    def percent(self) -> Optional[float]:
        now = self._read()
        idle, total = now[0] - self._last[0], now[1] - self._last[1]
        if total <= 0:
            return None
        self._last = now
        return max(0.0, min(100.0, 100.0 * (total - idle) / total))


def parse_size(text: str) -> int:
    """'1.35GiB', '714kB', '8.85GB' -> bytes."""
    m = re.match(r"\s*([\d.]+)\s*([kKMGTP]?)(i?)B", text or "")
    if not m:
        return 0
    base = 1024 if m.group(3) else 1000
    return int(float(m.group(1)) * base ** " KMGTP".index(m.group(2).upper() or " "))


class DockerService(DockerManager):

    # ---- basics -------------------------------------------------------
    def call(self, args: List[str], timeout: int = 60) -> str:
        code, out, err = self.run_docker_command(args, timeout=timeout)
        if code != 0:
            raise DockerError(err or out or f"docker {args[0]} failed (exit code {code}).")
        return out

    def _json_lines(self, args: List[str], timeout: int = 60) -> List[Dict[str, Any]]:
        return [json.loads(line) for line in self.call(args, timeout).splitlines() if line.strip().startswith("{")]

    def stream(self, args: List[str], on_line: Callable[[str], None],
               stop: Optional[threading.Event] = None, env: Optional[Dict[str, str]] = None) -> int:
        """Run docker and pass on each output line. Setting stop ends the docker client."""
        try:
            p = subprocess.Popen([self.docker_path] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                 bufsize=1, env={**os.environ, **env} if env else None,
                                 creationflags=self._get_subprocess_flags())
        except OSError as e:
            raise DockerError(f"Cannot run Docker: {e}")
        done = threading.Event()
        if stop is not None:
            def _watch():
                while not done.wait(0.2):
                    if stop.is_set():
                        p.terminate()
                        return
            threading.Thread(target=_watch, daemon=True).start()
        try:
            for line in iter(p.stdout.readline, ""):
                line = line.rstrip("\r\n")
                if line:
                    on_line(line)
            return p.wait()
        finally:
            done.set()
            p.stdout.close()

    # ---- engine -------------------------------------------------------
    @staticmethod
    def desktop_exe() -> Optional[Path]:
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), os.environ.get("LOCALAPPDATA")):
            if root:
                for sub in ("Docker/Docker", "Programs/DockerDesktop"):
                    exe = Path(root) / sub / "Docker Desktop.exe"
                    if exe.exists():
                        return exe
        return None

    def engine_info(self) -> Dict[str, Any]:
        """What is really there. running is True only when the engine itself answered."""
        cli = shutil.which(self.docker_path) or (self.docker_path if Path(self.docker_path).exists() else "")
        info: Dict[str, Any] = {"cli": cli, "desktop": str(self.desktop_exe() or ""), "running": False, "error": ""}
        if not cli:
            info["error"] = "The docker command was not found. Install Docker Desktop, or set its path in Settings."
            return info
        code, out, err = self.run_docker_command(["info", "--format", "{{json .}}"], timeout=15)
        data = {}
        try:
            data = json.loads(out)
        except ValueError:
            pass
        errors = data.get("ServerErrors") or []
        if code != 0 or errors or not data.get("ServerVersion"):
            info["error"] = (errors[0] if errors else err) or "The Docker engine did not answer."
            return info
        info.update(running=True, version=data["ServerVersion"], os=data.get("OperatingSystem", ""),
                    os_type=data.get("OSType", ""), cpus=data.get("NCPU", 0), memory=data.get("MemTotal", 0),
                    containers=data.get("Containers", 0), containers_running=data.get("ContainersRunning", 0),
                    containers_stopped=data.get("ContainersStopped", 0), images=data.get("Images", 0),
                    context=(data.get("ClientInfo") or {}).get("Context", ""), kernel=data.get("KernelVersion", ""),
                    root=data.get("DockerRootDir", ""), wsl2="wsl2" in data.get("KernelVersion", "").lower())
        return info

    def start_desktop(self):
        exe = self.desktop_exe()
        if not exe:
            raise DockerError("Docker Desktop is not installed in the usual folder.")
        subprocess.Popen([str(exe)], close_fds=True)

    @staticmethod
    def wsl_status() -> str:
        try:
            p = subprocess.run(["wsl.exe", "--list", "--verbose"], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return p.stdout.decode("utf-16-le", "ignore").replace("\x00", "").strip() or "No WSL distribution is installed."
        except (OSError, subprocess.SubprocessError):
            return "WSL is not available."

    # ---- images -------------------------------------------------------
    def images(self) -> List[Dict[str, Any]]:
        rows = self._json_lines(["image", "ls", "--no-trunc", "--format", "{{json .}}"])
        used: Dict[str, List[str]] = {}
        for c in self._json_lines(["ps", "-a", "--no-trunc", "--format", "{{json .}}"]):
            used.setdefault(c.get("Image", ""), []).append(c.get("Names", ""))
        out = []
        for r in rows:
            ref = f"{r['Repository']}:{r['Tag']}" if r["Tag"] != "<none>" else r["ID"]
            users = used.get(ref, []) + used.get(r["Repository"], []) * (r["Tag"] == "latest") + used.get(r["ID"], [])
            out.append({"ref": ref, "repository": r["Repository"], "tag": r["Tag"],
                        "id": r["ID"].replace("sha256:", "")[:12], "size": r.get("Size", ""),
                        "size_bytes": parse_size(r.get("Size", "")), "created": (r.get("CreatedAt") or "")[:19],
                        "oracle": guess_oracle_version(ref), "used_by": ", ".join(dict.fromkeys(users))})
        return out

    def image_exists(self, ref: str) -> bool:
        return self.run_docker_command(["image", "inspect", "--format", "{{.Id}}", image_ref(ref)], timeout=20)[0] == 0

    def inspect(self, kind: str, name: str) -> Dict[str, Any]:
        return json.loads(self.call([kind, "inspect", name]))[0]

    def pull(self, ref: str, on_line, stop=None):
        if self.stream(["pull", image_ref(ref)], on_line, stop) != 0:
            raise DockerError(f"Could not pull {ref}. See the log for the reason.")

    def load_image(self, tar: str, on_line, stop=None) -> List[str]:
        if not Path(tar).is_file():
            raise DockerError(f"File not found: {tar}")
        lines: List[str] = []
        code = self.stream(["load", "-i", str(Path(tar))], lambda l: (lines.append(l), on_line(l)), stop)
        if code != 0:
            raise DockerError("Docker could not load this file:\n" + "\n".join(lines[-3:]))
        return re.findall(r"Loaded image(?: ID)?: (\S+)", "\n".join(lines))

    def save_image(self, ref: str, tar: str, on_line, stop=None):
        part = Path(str(tar) + ".partial")
        code = self.stream(["save", "-o", str(part), image_ref(ref)], on_line, stop)
        if code != 0 or (stop is not None and stop.is_set()):
            part.unlink(missing_ok=True)
            raise DockerError("The image was not exported.")
        os.replace(part, tar)

    def tag_image(self, ref: str, new_ref: str):
        self.call(["tag", image_ref(ref), image_ref(new_ref)])

    def remove_image(self, ref: str):
        self.call(["image", "rm", image_ref(ref)], 120)   # never --force: Docker refuses if it is in use

    # ---- containers ---------------------------------------------------
    def containers(self) -> List[Dict[str, Any]]:
        ids = self.call(["ps", "-aq", "--no-trunc"]).split()
        if not ids:
            return []
        code, out, err = self.run_docker_command(["container", "inspect"] + ids, timeout=60)
        try:
            data = json.loads(out)
        except ValueError:
            raise DockerError(err or "Docker returned no container information.")
        return sorted((self._container_row(d) for d in data), key=lambda r: (not r["oracle"], r["name"]))

    def container(self, name: str) -> Dict[str, Any]:
        return self._container_row(self.inspect("container", name))

    def _container_row(self, d: Dict[str, Any]) -> Dict[str, Any]:
        state, cfg = d["State"], d["Config"]
        ports = []
        # HostConfig also covers stopped containers; Ports has the real numbers of running ones
        bindings = {**(d["HostConfig"].get("PortBindings") or {})}
        for port, hosts in (d["NetworkSettings"].get("Ports") or {}).items():
            if hosts:
                bindings[port] = hosts
        for port, hosts in bindings.items():
            for h in hosts or []:
                item = (h.get("HostIp") or "0.0.0.0", int(h["HostPort"] or 0), int(port.split("/")[0]))
                if item not in ports and item[0] != "::":
                    ports.append(item)
        mounts = [{"type": m["Type"], "source": m.get("Name") if m["Type"] == "volume" else
                   (self.host_source_to_windows(m.get("Source", "")) or m.get("Source", "")),
                   "target": m["Destination"], "rw": m.get("RW", True)} for m in d.get("Mounts", [])]
        env = dict(e.split("=", 1) for e in cfg.get("Env") or [] if "=" in e)
        labels = cfg.get("Labels") or {}
        version = (labels.get("tufu.oracle.version") or oracle_version_from_env(env)
                   or guess_oracle_version(cfg.get("Image", "") + " " + d["Name"]))
        return {
            "name": d["Name"].lstrip("/"), "id": d["Id"][:12], "image": cfg.get("Image", ""),
            "status": state["Status"], "health": (state.get("Health") or {}).get("Status", ""),
            "started": state.get("StartedAt", ""), "finished": state.get("FinishedAt", ""),
            "exit_code": state.get("ExitCode", 0), "oracle": version, "ports": ports,
            "ports_text": ", ".join(f"{p[1]}→{p[2]}" for p in ports),
            "mounts": mounts, "mounts_text": "; ".join(f"{m['source']} → {m['target']}" for m in mounts),
            "networks": ", ".join(d["NetworkSettings"].get("Networks") or {}),
            "memory_limit": d["HostConfig"].get("Memory", 0), "cpus": d["HostConfig"].get("NanoCpus", 0) / 1e9,
            "restart": (d["HostConfig"].get("RestartPolicy") or {}).get("Name", ""), "labels": labels,
            "env_names": sorted(env), "env": env,
            "storage": database_storage(mounts, version, labels),
        }

    def container_action(self, action: str, name: str) -> str:
        if action not in ("start", "stop", "restart", "pause", "unpause"):
            raise ValueError(f"Unknown action {action}")
        args = [action]
        if action in ("stop", "restart"):
            args += ["-t", "120"]   # Oracle needs time for SHUTDOWN IMMEDIATE
        return self.call(args + [container_name(name)], timeout=180)

    def rename_container(self, name: str, new: str):
        self.call(["rename", container_name(name), container_name(new)])

    def update_container(self, name: str, memory: int = 0, cpus: float = 0, restart: str = ""):
        args = ["update"]
        if memory:
            args += ["--memory", str(memory), "--memory-swap", str(memory * 2)]
        if cpus:
            args += ["--cpus", str(cpus)]
        if restart:
            args += ["--restart", restart]
        if len(args) > 1:
            self.call(args + [container_name(name)])

    def remove_container(self, name: str):
        """Remove a stopped container only. Volumes and Windows folders are never touched."""
        self.call(["container", "rm", container_name(name)], 120)

    def stats(self) -> Dict[str, Dict[str, Any]]:
        out = {}
        for r in self._json_lines(["stats", "--no-stream", "--format", "{{json .}}"], 30):
            used, _, limit = r.get("MemUsage", "").partition("/")
            out[r["Name"]] = {"cpu": float(r["CPUPerc"].rstrip("%") or 0), "mem": parse_size(used),
                              "mem_limit": parse_size(limit), "net": r.get("NetIO", ""),
                              "block": r.get("BlockIO", ""), "pids": r.get("PIDs", "")}
        return out

    # ---- volumes and networks ----------------------------------------
    def volumes(self) -> List[Dict[str, Any]]:
        use: Dict[str, List[str]] = {}
        for c in self.containers():
            for m in c["mounts"]:
                if m["type"] == "volume":
                    use.setdefault(m["source"], []).append(c["name"])
        return [{"name": v["Name"], "driver": v["Driver"], "used_by": ", ".join(use.get(v["Name"], []))}
                for v in self._json_lines(["volume", "ls", "--format", "{{json .}}"])]

    def create_volume(self, name: str):
        self.call(["volume", "create", container_name(name)])

    def remove_volume(self, name: str):
        self.call(["volume", "rm", container_name(name)])

    def networks(self) -> List[Dict[str, Any]]:
        return [{"name": n["Name"], "driver": n["Driver"], "scope": n["Scope"], "id": n["ID"][:12]}
                for n in self._json_lines(["network", "ls", "--format", "{{json .}}"])]

    def create_network(self, name: str):
        self.call(["network", "create", container_name(name)])

    def remove_network(self, name: str):
        self.call(["network", "rm", container_name(name)])

    # ---- Oracle helpers -----------------------------------------------
    SYSDBA_SCRIPT = (
        'if [ -z "$ORACLE_SID" ]; then '
        'ORACLE_SID=$(ps -eo args 2>/dev/null | sed -n "s/^ora_pmon_//p" | head -1); '
        '[ -z "$ORACLE_SID" ] && ORACLE_SID=$(grep -v "^#" /etc/oratab 2>/dev/null | grep : | head -1 | cut -d: -f1); '
        'export ORACLE_SID; fi; exec sqlplus -s "/ as sysdba"')

    def sysdba(self, name: str, sql: str, timeout: int = 60) -> Tuple[int, str]:
        """Run SQL as SYSDBA inside the container (operating system login, no password)."""
        code, out, err = self.execute_in_container_pipe(
            name, ["bash", "-lc", self.SYSDBA_SCRIPT],
            "SET HEADING OFF FEEDBACK OFF PAGESIZE 0 LINESIZE 400 DEFINE OFF\n" + sql.strip() + "\nEXIT;\n", timeout)
        return code, logger.scrub(out or err)


def local_time(iso: str) -> str:
    """Docker reports UTC, for example 2026-12-26T04:55:47.123456789Z."""
    try:
        t = datetime.datetime.fromisoformat(iso[:19]).replace(tzinfo=datetime.timezone.utc)
        return t.astimezone().strftime("%Y-%m-%d %H:%M") if t.year > 1 else ""
    except (ValueError, OSError, OverflowError):
        return ""


def oracle_version_from_env(env: Dict[str, str]) -> str:
    m = re.search(r"/product/(\d+)(?:\.(\d+))?", env.get("ORACLE_HOME", ""))
    if not m:
        return ""
    major = int(m.group(1))
    return f"{major}c" if major != 11 and major != 23 else ("11g" if major == 11 else "23ai")


def guess_oracle_version(text: str) -> str:
    """Version from an image name. Empty when the name does not say it is Oracle Database."""
    low = text.lower()
    if not re.search(r"oracle|database/(enterprise|standard|express|free)", low):
        return ""
    m = re.search(r"(?<!\d)(11|12|18|19|21|23)(?=c|g|ai|\.|-|:|$|\s)", low)
    if not m:
        return "Oracle"
    return {"11": "11g", "23": "23ai"}.get(m.group(1), m.group(1) + "c")


def database_storage(mounts: List[Dict[str, Any]], oracle: str, labels: Dict[str, str]) -> str:
    """
    Where the database files of an Oracle container are kept:
    'volume', 'folder', 'container' (inside the container: lost if it is removed) or ''.
    A mount below the data folder (for example only .../oradata/dpdump) does not protect the database.
    """
    if not oracle:
        return ""
    data = (labels.get("volume.data") or "/opt/oracle/oradata").rstrip("/")
    for m in mounts:
        t = m["target"].rstrip("/")
        if data == t or data.startswith(t + "/") or t in ("/ORCL", "/u02"):
            return "volume" if m["type"] == "volume" else "folder"
    return "container"


def summary(info: Dict[str, Any]) -> str:
    if not info.get("running"):
        return f"Docker engine is not running. {info.get('error', '')}"
    return f"Docker {info['version']} · {info['cpus']} CPUs · {format_bytes(info['memory'])}"
