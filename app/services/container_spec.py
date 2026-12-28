"""Everything needed to describe, check and preview a new Oracle container."""

import json
import os
import re
import shlex
import shutil
import socket
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app import system
from app.security.validate import container_name, image_ref
from app.services import host
from app.services.docker_service import ARCH_NAMES, DockerService, architecture, host_resources, oracle_version_from_env, guess_oracle_version
from app.utils import format_bytes

GB = 1024 ** 3
OK, WARN, FAIL = "ok", "warning", "fail"


@dataclass(frozen=True)
class ImageProfile:
    """How one family of Oracle images is configured. Empty variable name = not supported."""
    key: str
    title: str
    data_path: str
    dump_path: str
    sid: str = ""
    pdb: str = ""
    password: str = ""
    charset: str = ""
    edition: str = ""
    default_sid: str = "ORCLCDB"
    default_pdb: str = "ORCLPDB1"
    em_port: int = 0
    min_memory: int = 2 * GB
    # Image generates its own first password, which we replace over stdin: nothing in docker inspect
    generates_password: bool = False
    ready_text: str = ""
    note: str = ""


PROFILES: Dict[str, ImageProfile] = {p.key: p for p in (
    ImageProfile("official", "Oracle Database (oracle/docker-images build)", "/opt/oracle/oradata", "/opt/oracle/dpdump",
                 sid="ORACLE_SID", pdb="ORACLE_PDB", password="ORACLE_PWD", charset="ORACLE_CHARACTERSET",
                 edition="ORACLE_EDITION", em_port=5500, generates_password=True,
                 ready_text="DATABASE IS READY TO USE"),
    ImageProfile("registry12", "Oracle registry 12.2 image (/ORCL)", "/ORCL", "/opt/oracle/dpdump",
                 sid="DB_SID", pdb="DB_PDB", password="DB_PASSWD", em_port=5500,
                 note="This image starts with a published default password when none is set."),
    ImageProfile("gvenzl", "gvenzl/oracle-xe or oracle-free", "/opt/oracle/oradata", "/opt/oracle/dpdump",
                 pdb="ORACLE_DATABASE", password="ORACLE_PASSWORD", charset="ORACLE_CHARACTERSET",
                 default_sid="XE", default_pdb="XEPDB1", min_memory=1 * GB, ready_text="DATABASE IS READY TO USE"),
    ImageProfile("generic", "Unknown image (set variables yourself)", "/opt/oracle/oradata", "/opt/oracle/dpdump",
                 note="Nothing is known about this image. Only the variables you add yourself are sent."),
)}


@dataclass
class ImageFacts:
    """What was found by looking inside the image."""
    ref: str = ""
    profile: str = "generic"
    version: str = ""
    full_version: str = ""
    variables: List[str] = field(default_factory=list)   # read by the image's own scripts
    verified: bool = False
    data_path_exists: bool = False
    exposed: List[int] = field(default_factory=list)
    architecture: str = ""
    detail: str = ""

    def supports(self, variable: str) -> Optional[bool]:
        """True/False when the image's scripts were read, None when unknown."""
        if not variable:
            return False
        return (variable in self.variables) if self.verified else None


_PROBE = (
    'echo "HOME=$ORACLE_HOME"; for d in /opt/oracle/oradata /ORCL; do [ -d "$d" ] && echo "DIR=$d"; done; '
    'cat "${ORACLE_BASE:-/opt/oracle}"/*.sh /opt/oracle/*.sh /home/oracle/setup/*.sh 2>/dev/null '
    '| grep -oE "[$][{]?(ORACLE|DB|INIT|ENABLE|AUTO|APP)_[A-Z_]+" | tr -d "\\${" | sort -u | sed "s/^/VAR=/"')


def probe_image(docker: DockerService, ref: str) -> ImageFacts:
    """Read the image's start scripts in a throwaway container without network. Changes nothing."""
    meta = docker.inspect("image", image_ref(ref))
    cfg = meta.get("Config") or {}
    env = dict(e.split("=", 1) for e in cfg.get("Env") or [] if "=" in e)
    facts = ImageFacts(ref=ref, version=oracle_version_from_env(env) or guess_oracle_version(ref), architecture=architecture(meta.get("Architecture", "")))
    m = re.search(r"/product/([\d.]+c?)", env.get("ORACLE_HOME", ""))
    facts.full_version = m.group(1) if m else ""
    facts.exposed = sorted(int(p.split("/")[0]) for p in (cfg.get("ExposedPorts") or {}))
    code, out, err = docker.run_docker_command(
        ["run", "--rm", "--network", "none", "--label", "tufu.probe=1", "--entrypoint", "/bin/bash",
         image_ref(ref), "-c", _PROBE], timeout=60)
    dirs = re.findall(r"^DIR=(.+)$", out, re.M)
    facts.variables = re.findall(r"^VAR=(.+)$", out, re.M)
    facts.verified = code == 0 and bool(facts.variables)
    if "gvenzl" in ref or "ORACLE_PASSWORD" in facts.variables:
        facts.profile = "gvenzl"
    elif env.get("RUN_FILE") == "runOracle.sh" or "ORACLE_PWD" in facts.variables:
        facts.profile = "official"
    elif "DB_SID" in facts.variables or "/ORCL" in dirs:
        facts.profile = "registry12"
    facts.data_path_exists = PROFILES[facts.profile].data_path in dirs
    facts.detail = ("Start scripts read from the image." if facts.verified
                    else f"The image's scripts could not be read. {err[:200]}")
    return facts


@dataclass
class ContainerSpec:
    image: str = ""
    name: str = ""
    profile: str = "official"
    version: str = ""
    sid: str = "ORCLCDB"
    pdb: str = "ORCLPDB1"
    password: str = ""
    password_in_env: bool = False      # True: visible in 'docker inspect'
    charset: str = "AL32UTF8"
    edition: str = ""
    timezone: str = "Asia/Phnom_Penh"
    host_port: int = 1521
    container_port: int = 1521
    em_host_port: int = 0
    extra_ports: List[Tuple[int, int]] = field(default_factory=list)
    lan_access: bool = False
    storage: str = "volume"            # volume | folder
    volume: str = ""
    data_folder: str = ""
    data_path: str = "/opt/oracle/oradata"
    dump_folder: str = ""
    dump_path: str = "/opt/oracle/dpdump"
    extra_mounts: List[Tuple[str, str, bool]] = field(default_factory=list)   # source, target, read-only
    reuse_database: bool = False
    memory: int = 0
    cpus: float = 0
    shm: int = 1 * GB
    restart: str = "unless-stopped"
    network: str = ""
    env: Dict[str, str] = field(default_factory=dict)
    labels: Dict[str, str] = field(default_factory=dict)
    health_interval: int = 0
    arguments: List[str] = field(default_factory=list)
    emulate: str = ""                  # 'amd64' or 'arm64': the user accepted emulation of this processor

    @property
    def image_profile(self) -> ImageProfile:
        return PROFILES[self.profile]

    @property
    def service(self) -> str:
        """Service to log in to: the pluggable database when there is one."""
        return self.pdb or self.sid

    def template(self) -> Dict[str, Any]:
        """For saving: everything except secrets."""
        d = asdict(self)
        d.pop("password")
        d["env"] = {k: ("" if is_secret(k) else v) for k, v in self.env.items()}
        return d

    @classmethod
    def from_template(cls, data: Dict[str, Any]) -> "ContainerSpec":
        spec = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "password"})
        spec.extra_ports = [tuple(p) for p in spec.extra_ports]
        spec.extra_mounts = [tuple(m) for m in spec.extra_mounts]
        return spec

    def environment(self) -> Dict[str, str]:
        p = self.image_profile
        env = {"TZ": self.timezone} if self.timezone else {}
        if not self.reuse_database or p.key == "official":   # the official scripts need the SID to find the files
            for var, value in ((p.sid, self.sid), (p.pdb, self.pdb), (p.charset, self.charset), (p.edition, self.edition)):
                if var and value:
                    env[var] = value
        if p.password and self.password and not self.reuse_database and (self.password_in_env or not p.generates_password):
            env[p.password] = self.password
        env.update(self.env)
        return env

    def publish(self) -> List[Tuple[str, int, int]]:
        ip = "0.0.0.0" if self.lan_access else "127.0.0.1"
        ports = [(ip, self.host_port, self.container_port)]
        if self.em_host_port and self.image_profile.em_port:
            ports.append((ip, self.em_host_port, self.image_profile.em_port))
        return ports + [(ip, h, c) for h, c in self.extra_ports]

    def mounts(self) -> List[Tuple[str, str, str, bool]]:
        """(type, source, target, read-only)"""
        out = [("volume", self.volume, self.data_path, False) if self.storage == "volume"
               else ("bind", self.data_folder, self.data_path, False)]
        if self.dump_folder:
            out.append(("bind", self.dump_folder, self.dump_path, False))
        for src, target, ro in self.extra_mounts:
            out.append(("bind" if system.current.is_folder(src) else "volume", src, target, ro))
        return out

    def all_labels(self) -> Dict[str, str]:
        return {"tufu.managed": "true", "tufu.oracle.version": self.version, "tufu.oracle.sid": self.sid,
                "tufu.oracle.pdb": self.pdb, "tufu.image.profile": self.profile, **self.labels}

    def create_args(self, env_values: bool = False) -> List[str]:
        """
        Arguments after 'docker'. Values of secret variables are never included: '--env NAME' makes
        Docker read them from this process's environment. env_values shows the other values inline.
        """
        a = ["create", "--name", container_name(self.name),
             # Oracle's scripts refuse host names with an underscore
             "--hostname", re.sub(r"[^A-Za-z0-9-]", "-", self.name)[:63]]
        if self.emulate:
            a += ["--platform", f"linux/{self.emulate}"]
        for ip, host, cont in self.publish():
            a += ["--publish", f"{ip}:{int(host)}:{int(cont)}"]
        for kind, src, target, ro in self.mounts():
            a += ["--mount", f"type={kind},source={src},target={target}" + (",readonly" if ro else "")]
        for k, v in self.environment().items():
            a += ["--env", k if is_secret(k) else f"{k}={v}"]
        for k, v in self.all_labels().items():
            if v:
                a += ["--label", f"{k}={v}"]
        if self.memory:
            a += ["--memory", str(self.memory)]
        if self.cpus:
            a += ["--cpus", str(self.cpus)]
        if self.shm:
            a += ["--shm-size", str(self.shm)]
        if self.health_interval:
            a += ["--health-interval", f"{int(self.health_interval)}s"]
        a += ["--restart", self.restart or "no", "--stop-timeout", "120"]
        if self.network:
            a += ["--network", self.network]
        return a + [image_ref(self.image)] + list(self.arguments)

    def secret_env(self) -> Dict[str, str]:
        return {k: v for k, v in self.environment().items() if is_secret(k)}


def is_secret(name: str) -> bool:
    return bool(re.search(r"PWD|PASS|SECRET|TOKEN|KEY$", name.upper()))


# ---- previews ----------------------------------------------------------

def _ps(value: str) -> str:
    return value if re.fullmatch(r"[A-Za-z0-9_./:=-]+", value) else "'" + value.replace("'", "''") + "'"


def preview_command(spec: ContainerSpec, shell: str = "") -> str:
    """Command for the shell of this system, equal to what the application runs. Passwords are not in it."""
    bash = (shell or system.current.shell) == "bash"
    quote, more = (shlex.quote, " \\\n  ") if bash else (_ps, " `\n  ")
    args, lines, i = spec.create_args(), [], 1
    while i < len(args):
        if args[i].startswith("--") and i + 1 < len(args):
            lines.append(f"{args[i]} {quote(args[i + 1])}")
            i += 2
        else:
            lines.append(" ".join(quote(x) for x in args[i:]))
            break
    return "docker create" + more + more.join(lines)


def powershell_script(spec: ContainerSpec) -> str:
    head = ["# Created by TUFU DB Tools. Passwords are not stored in this file.", "$ErrorActionPreference = 'Stop'"]
    for name in spec.secret_env():
        head += [f"$secure = Read-Host 'Value for {name}' -AsSecureString",
                 f"$env:{name} = [System.Net.NetworkCredential]::new('', $secure).Password"]
    tail = [f"if ($LASTEXITCODE -eq 0) {{ docker start {_ps(spec.name)} }}"]
    tail += [f"Remove-Item Env:\\{name}" for name in spec.secret_env()]
    if spec.image_profile.generates_password and not spec.password_in_env and not spec.reuse_database:
        tail += ["# The image generates a first password and prints it in 'docker logs'.",
                 "# When the database is ready, change it:",
                 f"#   docker exec -it {spec.name} sqlplus / as sysdba"]
    return "\n".join(head + ["", preview_command(spec, "powershell")] + tail) + "\n"


def bash_script(spec: ContainerSpec) -> str:
    """The same for macOS and Linux."""
    out = ["#!/bin/bash", "# Created by TUFU DB Tools. Passwords are not stored in this file.", "set -euo pipefail"]
    for name in spec.secret_env():
        out += [f"read -rsp 'Value for {name}: ' {name}; echo", f"export {name}"]
    out += ["", preview_command(spec, "bash"), f"docker start {shlex.quote(spec.name)}"]
    if spec.image_profile.generates_password and not spec.password_in_env and not spec.reuse_database:
        out += ["# The image generates a first password and prints it in 'docker logs'.", "# When the database is ready, change it:",
                f"#   docker exec -it {spec.name} sqlplus / as sysdba"]
    return "\n".join(out) + "\n"


def shell_script(spec: ContainerSpec) -> str:
    return bash_script(spec) if system.current.shell == "bash" else powershell_script(spec)


def compose_yaml(spec: ContainerSpec) -> str:
    q = lambda v: json.dumps(str(v), ensure_ascii=False)   # a JSON string is a valid YAML string
    out = ["services:", f"  {q(spec.name)}:", f"    image: {q(spec.image)}", f"    container_name: {q(spec.name)}",
           f"    hostname: {q(re.sub(r'[^A-Za-z0-9-]', '-', spec.name)[:63])}",
           f"    restart: {q(spec.restart or 'no')}", "    stop_grace_period: 120s", "    ports:"]
    if spec.emulate:
        out.insert(-1, f"    platform: {q('linux/' + spec.emulate)}")
    out += [f"      - {q(f'{ip}:{h}:{c}')}" for ip, h, c in spec.publish()]
    if spec.environment():
        out.append("    environment:")
        out += [f"      {k}: " + (f"${{{k}:?set {k} first}}" if is_secret(k) else q(v))
                for k, v in spec.environment().items()]
    out.append("    volumes:")
    for kind, src, target, ro in spec.mounts():
        out += [f"      - type: {kind}", f"        source: {q(src)}", f"        target: {q(target)}"]
        if ro:
            out.append("        read_only: true")
    out.append("    labels:")
    out += [f"      {q(k)}: {q(v)}" for k, v in spec.all_labels().items() if v]
    if spec.memory:
        out.append(f"    mem_limit: {spec.memory}")
    if spec.cpus:
        out.append(f"    cpus: {spec.cpus}")
    if spec.shm:
        out.append(f"    shm_size: {spec.shm}")
    if spec.health_interval:
        out += ["    healthcheck:", f"      interval: {int(spec.health_interval)}s"]
    if spec.arguments:
        out.append(f"    command: {json.dumps(spec.arguments)}")
    if spec.network:
        out += [f"    networks: [{q(spec.network)}]", "networks:", f"  {q(spec.network)}:", "    external: true"]
    vols = [src for kind, src, _, _ in spec.mounts() if kind == "volume"]
    if vols:
        out.append("volumes:")
        for v in vols:
            out += [f"  {q(v)}:", f"    name: {q(v)}"]
    return "\n".join(out) + "\n"


# ---- checks ------------------------------------------------------------

@dataclass
class Check:
    title: str
    status: str
    detail: str

    def __post_init__(self):
        self.title, self.detail = system.words(self.title), system.words(self.detail)


def port_in_use(port: int) -> bool:
    """True when any program on this computer listens on the port, or Windows does not allow using it."""
    # Docker Desktop's own listeners do not make a second bind fail, so the list of Windows is asked first
    if port in (host.api.listening_ports() or ()):
        return True
    for family, addr in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET, "0.0.0.0")):
        with socket.socket(family, socket.SOCK_STREAM) as s:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                s.bind((addr, port))
            except OSError:
                return True
    return False


def reserved_ports(containers: List[Dict[str, Any]]) -> Dict[int, str]:
    return {p[1]: c["name"] for c in containers for p in c["ports"] if p[1]}


def suggest_port(start: int, taken: Dict[int, str]) -> int:
    for port in range(max(1024, start), 65535):
        if port not in taken and not port_in_use(port):
            return port
    raise ValueError("No free port was found.")


def recommend_resources(docker_memory: int, docker_cpus: int, ram_total: int, ram_free: int,
                        min_memory: int = 2 * GB) -> Dict[str, Any]:
    """Half of what Docker has, at least the image minimum, at most 8 GB."""
    limit = min([x for x in (docker_memory, ram_total) if x] or [min_memory])
    memory = max(min_memory, min(limit // 2, 8 * GB))
    memory = memory // (GB // 2) * (GB // 2)
    return {"memory": int(memory), "cpus": max(1, min(4, (docker_cpus or 2) // 2)),
            "tight": ram_free is not None and ram_free < min_memory, "possible": limit >= min_memory}


@dataclass
class StorageContent:
    """What a storage location already holds. databases = complete ones; other = anything else."""
    databases: List[str] = field(default_factory=list)
    other: List[str] = field(default_factory=list)
    versions: Dict[str, str] = field(default_factory=dict)   # SID -> Oracle version that last used the files

    @property
    def empty(self) -> bool:
        return not self.databases and not self.other


_HARMLESS = ("dpdump", "lost+found", "desktop.ini")


def _oratab_versions(text: str) -> Dict[str, str]:
    """The official images keep 'ORCLCDB:/opt/oracle/product/12.2.0.1/dbhome_1:N' next to the database files."""
    return {sid.upper(): v for sid, v in re.findall(r"^(\w+):\S*?/product/(\d+(?:\.\d+)*)", text, re.M)}


def same_release(a: str, b: str) -> bool:
    """12.1 and 12.2 files are not interchangeable; from 18 on only the first number counts."""
    x, y = ([int(n) for n in re.findall(r"\d+", v)[:2]] for v in (a, b))
    return x[:1] == y[:1] and (x[0] > 12 or len(x) < 2 or len(y) < 2 or x[1] == y[1])


def inspect_folder(folder: str) -> StorageContent:
    out, root = StorageContent(), Path(folder)
    if not root.exists():
        return out
    for sub in root.iterdir():
        if sub.is_dir() and any(sub.glob("*.ctl")) and any(sub.glob("system*.dbf")):
            out.databases.append(sub.name)
        elif sub.name.lower() not in _HARMLESS:
            out.other.append(sub.name)
    if out.databases:   # the image keeps the settings of a complete database here
        out.other = [n for n in out.other if n != "dbconfig"]
        for f in root.glob("dbconfig/*/oratab"):
            try:
                out.versions.update(_oratab_versions(f.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
    return out


def inspect_volume(docker: DockerService, volume: str, image: str) -> Optional[StorageContent]:
    """Reads the volume in a throwaway container, mounted read-only. None if it could not be read."""
    if volume not in [v["name"] for v in docker.volumes()]:
        return StorageContent()
    code, out, _ = docker.run_docker_command(
        ["run", "--rm", "--network", "none", "--label", "tufu.probe=1",
         "--mount", f"type=volume,source={container_name(volume)},target=/tufu_probe,readonly,volume-nocopy",
         "--entrypoint", "/bin/bash", image_ref(image), "-c",
         'cd /tufu_probe && ls -A1 | while read -r d; do f=$(ls "$d" 2>/dev/null); '
         'if echo "$f" | grep -q "\\.ctl$" && echo "$f" | grep -q "^system.*\\.dbf$"; '
         'then echo "DB=$d"; else echo "OTHER=$d"; fi; done; cat dbconfig/*/oratab 2>/dev/null; echo DONE'], timeout=60)
    if code != 0 or "DONE" not in out:
        return None
    found = StorageContent(re.findall(r"^DB=(.+)$", out, re.M),
                           [n for n in re.findall(r"^OTHER=(.+)$", out, re.M) if n.lower() not in _HARMLESS])
    if found.databases:
        found.other = [n for n in found.other if n != "dbconfig"]
        found.versions = _oratab_versions(out)
    return found


# ---- Windows folders used by containers --------------------------------

def canonical(path: str) -> str:
    """One spelling for one folder: links, junctions, SUBST drives, short names, slashes and letter case are resolved."""
    return system.current.canonical(path)


def overlap(a: str, b: str) -> bool:
    """The same folder, or one inside the other."""
    x, y = canonical(a), canonical(b)
    return system.current.inside(x, y) or system.current.inside(y, x)


def _holds_database(path: str) -> bool:
    """Oracle files directly in this folder, or in a subfolder named after a database."""
    p = Path(path)
    try:
        return p.is_dir() and any(any(p.glob(pattern)) for pattern in ("*.ctl", "system*.dbf", "*/*.ctl", "*/system*.dbf"))
    except OSError:
        return False


def _is_windows(path: str) -> bool:
    return system.current.is_folder(path or "")


def check_mapped_folders(spec: ContainerSpec, containers: List[Dict[str, Any]]) -> List[Check]:
    """No folder with database files may be reachable from two containers, or be mixed with dump files."""
    out: List[Check] = []
    fail = lambda text: out.append(Check("Windows folders", FAIL, text))
    data = spec.data_folder if spec.storage == "folder" and _is_windows(spec.data_folder) else ""
    mine = [("dump", spec.dump_folder)] if _is_windows(spec.dump_folder) else []
    mine += [("extra", src) for src, _, _ in spec.extra_mounts if _is_windows(src)]
    if data:
        if system.current.is_root(canonical(data)):
            fail(f"{data} is a whole drive or a folder of the system. Choose a folder of its own for the database files.")
        for _, folder in mine:
            if overlap(data, folder):
                fail(f"The database folder {data} and the mapped folder {folder} overlap. Keep database files apart from every other folder.")
    for i, (_, a) in enumerate(mine):
        for _, b in mine[i + 1:]:
            if canonical(a) == canonical(b):
                fail(f"{a} is mapped twice.")
        if _holds_database(a):
            fail(f"{a} contains Oracle database files. Choose a separate folder for dump files and scripts.")
    if spec.storage == "volume" and spec.volume and spec.volume in [src for src, _, _ in spec.extra_mounts]:
        fail(f"The volume {spec.volume} is mapped twice.")
    shared = []
    for c in containers:
        base = next((m["target"].rstrip("/") for m in c["mounts"] if m["target"].rstrip("/") in ("/opt/oracle/oradata", "/ORCL", "/u02")), None)
        for m in c["mounts"]:
            source, where = m["source"], f"container '{c['name']}'"
            if m["type"] == "volume":
                if source in [src for src, _, _ in spec.extra_mounts]:
                    fail(f"The volume {source} already belongs to {where}.")
                continue
            if not _is_windows(source):
                continue
            is_data = m["target"].rstrip("/") == base or _holds_database(source)
            if data and overlap(data, source):
                fail(f"The database folder {data} overlaps {source}, which {where} uses (also while it is stopped). "
                     "Two containers must never open the same database files.")
            for kind, folder in mine:
                if overlap(folder, source):
                    if is_data:
                        fail(f"{folder} overlaps the database files of {where} in {source}.")
                    elif kind == "dump":
                        shared.append(f"{source} ({c['name']})")
    if shared:
        out.append(Check("Shared dump folder", WARN, f"The dump folder is also used by {', '.join(shared)}. "
                         "Files of both databases will be mixed, and a cleanup in one affects the other."))
    if not out and (data or mine):
        out.append(Check("Windows folders", OK, "No other container uses these folders."))
    return out


def preflight(docker: DockerService, spec: ContainerSpec, facts: Optional[ImageFacts] = None) -> List[Check]:
    checks: List[Check] = []
    add = lambda title, status, detail: checks.append(Check(title, status, detail))
    p = spec.image_profile

    info = docker.engine_info()
    if not info["running"]:
        add("Docker engine", FAIL, info["error"])
        return checks
    linux = info["os_type"] == "linux"
    add("Docker engine", OK if linux else FAIL,
        f"Running, version {info['version']}" if linux else "Switch Docker Desktop to Linux containers.")

    try:
        exists = docker.image_exists(spec.image)
        add("Image", OK if exists else FAIL,
            f"{spec.image} is on this computer; nothing will be downloaded." if exists
            else f"{spec.image} is not on this computer. Import or pull it first.")
    except ValueError as e:
        exists = False
        add("Image", FAIL, str(e))
    check_architecture(add, facts.architecture if facts else "", info.get("arch", ""), spec.emulate)

    containers = docker.containers()
    try:
        container_name(spec.name)
        clash = spec.name.lower() in [c["name"].lower() for c in containers]
        add("Container name", FAIL if clash else OK,
            f"'{spec.name}' already exists. Choose another name." if clash else f"'{spec.name}' is free.")
    except ValueError as e:
        add("Container name", FAIL, str(e))

    taken, seen = reserved_ports(containers), set()
    for _, host, cont in spec.publish():
        if not (1 <= host <= 65535 and 1 <= cont <= 65535):
            add(f"Port {host}", FAIL, "Ports must be between 1 and 65535.")
        elif host in seen:
            add(f"Port {host}", FAIL, "This port is used twice in this configuration.")
        elif host in taken or port_in_use(host):
            who = f"container '{taken[host]}'" if host in taken else "another program"
            add(f"Port {host}", FAIL, f"Used by {who}. Port {suggest_port(host + 1, taken)} is free.")
        else:
            add(f"Port {host}", OK, f"Free. Connects to port {cont} in the container.")
        seen.add(host)
    if spec.lan_access:
        add("Network access", WARN, "Other computers on your network can reach this database. "
            "Allow only trusted addresses in Windows Firewall.")

    # storage
    needed = 1 * GB if spec.reuse_database else 6 * GB
    existing: Optional[StorageContent] = StorageContent()
    if spec.storage == "folder":
        folder = Path(spec.data_folder) if spec.data_folder else None
        if not folder or not folder.is_absolute():
            add("Database folder", FAIL, "Choose a Windows folder for the database files.")
        else:
            existing = inspect_folder(str(folder))
            _check_folder(add, "Database folder", folder, needed)
            add("Windows folder for database files", WARN,
                "Oracle database files on a Windows folder are slower and can fail to initialize. "
                "A Docker volume is safer; keep the Windows folder for dump files.")
    else:
        try:
            container_name(spec.volume)
            existing = inspect_volume(docker, spec.volume, spec.image) if exists else StorageContent()
            add("Database volume", OK if existing is not None else FAIL, f"Docker volume '{spec.volume}'."
                if existing is not None else f"The volume '{spec.volume}' could not be read.")
            others = [c["name"] for c in containers for m in c["mounts"]
                      if m["type"] == "volume" and m["source"] == spec.volume]
            if others:
                add("Volume already used", FAIL, f"'{spec.volume}' belongs to container {', '.join(others)}. "
                    "Two containers must never open the same database files.")
        except ValueError as e:
            add("Database volume", FAIL, str(e))
    if existing is None:
        pass   # already reported as a failure above
    elif spec.reuse_database:
        if not existing.databases:
            add("Existing database", FAIL, "No complete Oracle database was found in this storage"
                + (f". It only contains: {', '.join(existing.other[:5])}." if existing.other else "; it is empty."))
        elif spec.sid.upper() not in [x.upper() for x in existing.databases]:
            add("Existing database", FAIL, f"The storage contains {', '.join(existing.databases)}, not {spec.sid}. Change the SID.")
        else:
            files = existing.versions.get(spec.sid.upper(), "")
            image = (facts.full_version if facts else "") or re.sub(r"[^\d.]", "", spec.version)
            if files and image and not same_release(files, image):
                add("Existing database", FAIL, f"These files belong to Oracle {files}, but the image is Oracle {image}. Starting it could damage the "
                    "database. Use an image of the same version, or copy the data with a backup and restore.")
            elif files and image:
                add("Existing database", OK, f"Database {spec.sid} (Oracle {files}) will be reused, not recreated.")
            else:
                add("Existing database", WARN, f"Database {spec.sid} will be reused, not recreated. Its Oracle version could not be read from the files: "
                    "make sure that this image has the same version.")
    elif existing.databases:
        add("Existing database", FAIL, f"This storage already contains a database ({', '.join(existing.databases)}). "
            "Choose 'Reuse an existing database' or another location. Nothing will be overwritten.")
    elif existing.other:
        add("Existing database", FAIL, f"This storage is not empty ({', '.join(existing.other[:5])}) and may hold an unfinished "
            "database. Choose another location. Nothing will be overwritten.")
    else:
        add("Existing database", OK, "The storage is empty; a new database will be created.")

    if spec.dump_folder:
        _check_folder(add, "Dump folder", Path(spec.dump_folder), GB // 2)
    else:
        add("Dump folder", WARN, "No Windows folder for dump files: backup and restore will not work.")
    checks.extend(check_mapped_folders(spec, containers))
    targets = [m[2].rstrip("/") for m in spec.mounts()]
    bad = [t for t in targets if not re.fullmatch(r"/[A-Za-z0-9_./-]+", t) or ".." in t]
    commas = [m[1] for m in spec.mounts() if "," in m[1]]
    if bad or commas or len(set(targets)) != len(targets):
        add("Folder mapping", FAIL, "Container paths must be different absolute Linux paths, "
            "and Windows paths cannot contain a comma.")
    else:
        add("Folder mapping", OK, ", ".join(targets))

    # memory
    pc = host_resources()
    if spec.memory and spec.memory < p.min_memory:
        add("Memory limit", FAIL, f"This image needs at least {format_bytes(p.min_memory)}.")
    elif spec.memory > info["memory"]:
        add("Memory limit", FAIL, f"Docker only has {format_bytes(info['memory'])}.")
    else:
        add("Memory limit", OK, format_bytes(spec.memory) if spec.memory else "No limit")
    if pc["ram_free"] is None:
        add("Free memory", WARN, "The free memory of this computer could not be measured.")
    elif pc["ram_free"] < p.min_memory:
        add("Free memory", WARN, f"Only {format_bytes(pc['ram_free'])} of memory is free on this computer. "
            "Close other programs first, or initialization will be slow.")
    else:
        add("Free memory", OK, f"{format_bytes(pc['ram_free'])} free")
    if spec.cpus > info["cpus"]:
        add("CPU limit", FAIL, f"Docker only has {info['cpus']} CPUs.")

    # names and password
    if p.key == "official":
        ok = re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,11}", spec.sid or "")
        add("Oracle SID", OK if ok else FAIL, spec.sid if ok else "The SID must be 1 to 12 letters and digits.")
        if spec.pdb and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,29}", spec.pdb):
            add("PDB name", FAIL, "Use letters, digits and _ only.")
    add("Password", *check_password(spec))

    # variables the image does not read must not look as if they worked
    if facts and facts.verified:
        known = {"TZ"}
        ignored = [k for k in spec.environment() if k not in known and k not in facts.variables]
        if ignored:
            add("Image variables", WARN, f"This image does not read {', '.join(ignored)}: they will have no effect.")
        else:
            add("Image variables", OK, "Every variable is read by the image's own scripts.")
        if not facts.data_path_exists:
            add("Database path", WARN, f"{spec.data_path} does not exist in the image. Check the path.")
    else:
        add("Image variables", WARN, "The image's scripts could not be read, so its variables are not verified.")
    return checks


def check_architecture(add, image: str, engine: str, emulate: str):
    """An image for another processor is refused until the user asked for emulation. It is never turned on by itself."""
    if not image or not engine:
        return
    if image == engine:
        add("Processor", OK, f"Image and Docker both use {ARCH_NAMES.get(engine, engine)}.")
        return
    text = f"The image is made for {ARCH_NAMES.get(image, image)}, but Docker runs on {ARCH_NAMES.get(engine, engine)}."
    if emulate == image:
        add("Processor", WARN, text + " It will run with emulation, as you chose: this is slow, not tested by this project, and Oracle can fail or crash. "
                                      "Do not keep data in it that you cannot lose.")
    else:
        add("Processor", FAIL, text + " Use an image for this processor, or connect to a database on another computer (Connections). "
                                      "You can also turn on emulation in Advanced options > Image, but Oracle is not reliable with it.")


def shared_folders() -> Optional[List[str]]:
    """Windows folders already approved in Docker Desktop. None when that is unknown or not needed (WSL2)."""
    try:
        path = system.current.docker_settings()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (AttributeError, OSError, ValueError):
        return None
    folders = data.get("FilesharingDirectories")
    return [str(f) for f in folders] if isinstance(folders, list) else None


def _inside(folder: Path, parent: str) -> bool:
    return system.current.inside(system.current.key(str(folder)), system.current.key(parent))


def _check_folder(add, title: str, folder: Path, needed: int):
    wrong = system.current.usable(folder)
    if wrong:
        add(title, FAIL, wrong)
        return
    parent = folder
    while not parent.exists():
        parent = parent.parent
    try:
        # A folder, not a file: normal users may create folders in C:\ but no files
        probe = parent / f".tufu_write_test_{os.getpid()}"
        probe.mkdir()
        probe.rmdir()
    except OSError:
        add(title, FAIL, f"Windows does not allow writing to {parent}.")
        return
    shared = shared_folders()
    if shared is not None and not any(_inside(folder, s) for s in shared):
        add("Sharing permission", WARN, f"Docker Desktop has not shared {folder} yet. It may ask 'Do you want to share it?' when the "
            "container is created. Choose Yes, or creation cannot continue.")
    free = shutil.disk_usage(system.current.disk_of(folder)).free
    text = f"{folder} · {format_bytes(free)} free" + ("" if folder.exists() else " · will be created")
    add(title, OK if free > needed else FAIL,
        text if free > needed else f"{text}. At least {format_bytes(needed)} is needed.")


def check_password(spec: ContainerSpec) -> Tuple[str, str]:
    p, pwd = spec.image_profile, spec.password
    if not pwd:
        if spec.reuse_database:
            return WARN, "Enter the existing SYSTEM password so a connection can be saved."
        return (FAIL, "A password is required.") if p.password else (WARN, "This image has no known password variable.")
    if spec.reuse_database:
        return OK, "Used only to connect."
    # The images pass it through shell scripts and sed, so only plain characters are safe there
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_#-]{7,29}", pwd):
        return FAIL, "Use 8 to 30 letters, digits, _ # or -, starting with a letter."
    if not (re.search(r"[a-z]", pwd) and re.search(r"[A-Z]", pwd) and re.search(r"\d", pwd)):
        return FAIL, "Use at least one small letter, one capital letter and one digit."
    if p.password and (spec.password_in_env or not p.generates_password):
        return WARN, f"Will be passed as {p.password}: anyone who can run 'docker inspect' can read it."
    return OK, "Set inside the database after it starts. It is not visible in 'docker inspect'."
