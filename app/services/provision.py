"""Create an Oracle container and wait until the database really answers."""

import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from app import system
from app.core.jobs import Job, JobFailed
from app.logger import logger
from app.services import oracle_service
from app.services.container_spec import FAIL, ContainerSpec, ImageFacts, preflight
from app.services.docker_service import DockerService

# What has really been proven so far, in this order. "login" is the only one that means: ready to use from Windows.
STAGES = [("created", "Container created"), ("running", "Container running"), ("listener", "Listener ready"), ("open", "Instance open"),
          ("pdb", "Pluggable database open"), ("login", system.words("Login from Windows tested"))]
READY, UNVERIFIED, NOT_READY = "ready", "login not tested", "not ready"

STEPS = ["Creating container", "Starting container", "Initializing database", "Starting listener",
         "Waiting for database", "Testing connection", "Database ready"]

CREATE_TIMEOUT = 180

_STATE_SQL = """
SELECT 'STATUS=' || status || ';VERSION=' || version FROM v$instance;
SELECT 'MODE=' || open_mode || ';NAME=' || name FROM v$database;
SELECT 'CHARSET=' || value FROM nls_database_parameters WHERE parameter = 'NLS_CHARACTERSET';
SELECT 'PDB=' || name || ':' || open_mode FROM v$pdbs WHERE name <> 'PDB$SEED';
"""


def database_state(docker: DockerService, container: str) -> Dict[str, Any]:
    """Ask the instance itself, from inside the container."""
    _, out = docker.sysdba(container, _STATE_SQL)
    get = lambda key: (re.search(rf"{key}=([^;\r\n]+)", out) or [None, ""])[1].strip()
    return {"status": get("STATUS"), "version": get("VERSION"), "open_mode": get("MODE"), "name": get("NAME"),
            "charset": get("CHARSET"), "pdbs": dict(re.findall(r"PDB=([^:\s]+):([^\r\n]+)", out)), "raw": out}


def set_passwords(docker: DockerService, container: str, password: str):
    """Set SYS and SYSTEM over stdin: the password is in no command line, log or container setting."""
    logger.register_secret(password)
    code, out = docker.sysdba(container, f"""
WHENEVER SQLERROR EXIT 1
ALTER USER SYS IDENTIFIED BY "{password}";
ALTER USER SYSTEM IDENTIFIED BY "{password}";
PROMPT PASSWORDS_SET
""")
    if "PASSWORDS_SET" not in out or "ORA-" in out:
        raise JobFailed(f"The database is running, but its password could not be set:\n{out}")


def provision(job: Job, docker: DockerService, spec: ContainerSpec, facts: Optional[ImageFacts] = None,
              register: Optional[Callable[[Dict[str, Any]], str]] = None, timeout: int = 5400) -> Dict[str, Any]:
    """Runs inside a job. Never removes anything: a failed container is kept so its logs can be read."""
    logger.register_secret(spec.password)
    job.status("Checking the configuration", state="Validating")
    failed = [c for c in preflight(docker, spec, facts) if c.status == FAIL]
    if failed:
        raise JobFailed("Checks failed:\n" + "\n".join(f"{c.title}: {c.detail}" for c in failed))

    reached = _stages(job)
    job.status(STEPS[0])
    for kind, src, _, ro in spec.mounts():
        if kind == "bind" and not ro:
            Path(src).mkdir(parents=True, exist_ok=True)
    lines = []
    # Docker Desktop waits forever for an answer to its folder sharing question, so this step has its own time limit
    halt, late, told = threading.Event(), threading.Event(), threading.Event()

    def _limit():
        started = time.time()
        while not halt.wait(0.5):
            if time.time() - started > 6 and not told.is_set() and any(m[0] == "bind" for m in spec.mounts()):
                told.set()
                job.status("Creating container - if Docker Desktop asks to share a folder, choose Yes", state="Waiting")
            if job.stop_event.is_set() or time.time() - started > CREATE_TIMEOUT:
                if not job.stop_event.is_set():
                    late.set()
                halt.set()
    threading.Thread(target=_limit, daemon=True).start()
    try:
        code = docker.stream(spec.create_args(), lambda l: (lines.append(l), job.log(l)), halt, spec.secret_env())
    finally:
        halt.set()
    job.check_cancel()
    if late.is_set():
        raise JobFailed(f"Docker did not create the container within {CREATE_TIMEOUT} seconds. Docker Desktop is probably "
                        "waiting for you to allow sharing of a Windows folder. Look for its question, choose Yes, and try again. "
                        "You can also add the folder in Docker Desktop > Settings > Resources > File sharing.")
    if code != 0:
        raise JobFailed("Docker could not create the container:\n" + "\n".join(lines[-3:]))

    reached["created"] = True
    job.check_cancel()
    job.status(STEPS[1])
    docker.container_action("start", spec.name)
    return follow_up(job, docker, spec, register, timeout)


def _stages(job: Job) -> Dict[str, bool]:
    """Kept in the job, so the page shows what was reached even when a later step fails."""
    return job.meta.setdefault("stages", {k: False for k, _ in STAGES})


def follow_up(job: Job, docker: DockerService, spec: ContainerSpec, register: Optional[Callable[[Dict[str, Any]], str]] = None,
              timeout: int = 5400) -> Dict[str, Any]:
    """Wait for a container that already exists and test it. Also used to continue waiting. Never creates or removes anything."""
    logger.register_secret(spec.password)
    reached = _stages(job)
    reached["created"] = True
    phase = {"name": STEPS[2], "pct": None, "ready": False, "error": ""}
    job.status(STEPS[2] if not spec.reuse_database else STEPS[4])

    def on_line(line: str):
        job.log(line)
        m = re.match(r"\s*(\d{1,3})% complete", line)   # printed by Oracle's own DBCA
        if m and not spec.reuse_database:
            phase["pct"] = float(m.group(1))
            job.status(f"{STEPS[2]} ({m.group(1)}% reported by Oracle DBCA)", phase["pct"])
        if spec.image_profile.ready_text and spec.image_profile.ready_text in line:
            phase["ready"] = True
        if "DATABASE SETUP WAS NOT SUCCESSFUL" in line or "doesn't have enough memory" in line:
            phase["error"] = line.strip("# ")

    logs_done = threading.Event()
    follow = threading.Thread(target=lambda: docker.stream(["logs", "-f", spec.name], on_line, logs_done), daemon=True)
    follow.start()
    try:
        state = _wait_open(job, docker, spec, phase, timeout)
        reached.update(running=True, listener=True, open=True, pdb=True)
        if spec.password and not spec.reuse_database and spec.image_profile.generates_password and not spec.password_in_env:
            job.log("Setting the SYS and SYSTEM passwords inside the database.")
            set_passwords(docker, spec.name, spec.password)
        job.status(STEPS[5])
        service = spec.service if (spec.pdb and spec.pdb.upper() in state["pdbs"]) or not state["pdbs"] else next(iter(state["pdbs"]))
        prof = {"container": spec.name, "service": service, "username": "system", "password": spec.password,
                "host": "localhost", "port": spec.host_port, "windows_dump_path": spec.dump_folder,
                "container_dump_path": spec.dump_path if spec.dump_folder else "", "docker_path": docker.docker_path,
                "last_backup": "", "last_restore": "", "environment": "Local", "oracle_version": spec.version}
        result: Dict[str, Any] = {"state": state, "profile": prof, "connected": False, "readiness": UNVERIFIED}
        charset = state.get("charset", "")
        if not spec.reuse_database and spec.charset and charset and charset != spec.charset:
            job.warn(f"You asked for {spec.charset}, but the database uses {charset}.")
        # Saved before the login test: when the login fails, the connection can be corrected instead of typed again
        if register:
            result["profile_name"] = job.meta["profile_name"] = register(prof)
            job.log(f"Connection saved: {result['profile_name']}")
        if spec.password:
            info = _wait_login(job, prof)
            reached["login"] = True
            result.update(connected=True, info=info, readiness=READY)
            job.log(f"Connected to {info['name']} as SYSTEM · Oracle {info['version']} · "
                    f"{info['open_mode']} · {info['charset']}")
            if spec.version and info["version"].split(".")[0] != re.sub(r"\D", "", spec.version):
                job.warn(f"You selected Oracle {spec.version}, but the database is {info['version']}.")
        else:
            job.warn("No password was given, so the login from Windows was not tested.")
        job.status(STEPS[6] if result["connected"] else "The database is open. The login from Windows was not tested.", 100)
        return result
    finally:
        logs_done.set()


def _wait_open(job: Job, docker: DockerService, spec: ContainerSpec, phase: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    deadline, listener, reached = time.time() + timeout, False, _stages(job)
    while time.time() < deadline:
        job.check_cancel()
        box = docker.container(spec.name)
        if box["status"] not in ("running", "created"):
            raise JobFailed(f"{phase['error'] or 'The container stopped'} (exit code {box['exit_code']}). "
                            "The container was kept: open its logs to see why.")
        reached["running"] = box["status"] == "running"
        if phase["error"]:
            raise JobFailed(f"Initialization failed: {phase['error']}. The container was kept: open its logs to see why.")
        # While a new database is being built, wait for the image's own signal before testing it
        building = not spec.reuse_database and spec.image_profile.ready_text and not phase["ready"]
        if not building:
            if not listener:
                code, out, _ = docker.run_docker_command(
                    ["exec", spec.name, "bash", "-lc", "lsnrctl status >/dev/null 2>&1 && echo UP"], timeout=30)
                listener = "UP" in out
                job.status(STEPS[4] if listener else STEPS[3])
            state = database_state(docker, spec.name)
            reached.update(listener=listener, open=state["status"] == "OPEN")
            pdbs_open = all(m.startswith("READ WRITE") for m in state["pdbs"].values())
            if listener and state["status"] == "OPEN" and state["open_mode"].startswith("READ WRITE") and pdbs_open:
                return state
        job.stop_event.wait(5)
    raise JobFailed("The database was not ready in time. The container is still there: continue waiting, or check its logs.")


def _wait_login(job: Job, prof: Dict[str, Any]) -> Dict[str, Any]:
    """The listener learns about services up to a minute after the database opens, so retry for a while."""
    error = ""
    for _ in range(18):
        job.check_cancel()
        try:
            return oracle_service.check(prof)
        except oracle_service.OracleError as e:
            error = str(e)
            if oracle_service.LOGIN_REFUSED.search(error):
                break
        job.stop_event.wait(5)
    raise JobFailed(f"The database is open, but logging in from Windows failed:\n{error}")
