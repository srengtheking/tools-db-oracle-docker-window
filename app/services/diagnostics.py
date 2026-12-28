"""Explain common Oracle and Docker errors, and run read-only checks for evidence."""

import re
from typing import Any, Dict, List, NamedTuple, Tuple

from app.docker_manager import DockerManager
from app.services import oracle_service as ora
from app.services.docker_service import DockerService


class Entry(NamedTuple):
    code: str
    title: str
    causes: Tuple[str, ...]
    commands: Tuple[str, ...]
    fix: str
    pattern: str = ""


_ALERT = "SELECT status FROM v$instance;"
CATALOG: List[Entry] = [
    Entry("ORA-01034", "Oracle is not available", ("The database instance is not started.", "The container is still initializing.", "ORACLE_SID is wrong."),
          ("docker logs --tail 100 <container>", _ALERT), "Start the container and wait for 'Database ready'. If it stays down, read the container log for the first error."),
    Entry("ORA-01078", "Failure in processing system parameters", ("The parameter file (spfile/init.ora) is missing or damaged.", "The database storage is not mounted."),
          ("docker exec <container> ls -l /opt/oracle/oradata/dbconfig",), "Check that the original database volume or folder is mapped to the data path. Do not create a new database over it."),
    Entry("LRM-00109", "Could not open the parameter file", ("The init file for this SID does not exist.", "The container was recreated without its database storage, or with another SID."),
          ("docker exec <container> ls -l /opt/oracle/oradata/dbconfig",), "Use the original SID and storage location when you recreate the container ('Reuse an existing database')."),
    Entry("ORA-00257", "Archiver error: archive storage is full", ("The Fast Recovery Area or archive destination is full.",),
          ("SELECT * FROM v$recovery_area_usage;", "SELECT name, space_limit, space_used FROM v$recovery_file_dest;"),
          "Make a backup, then delete obsolete archive logs with RMAN, or raise DB_RECOVERY_FILE_DEST_SIZE. Never delete archive log files by hand."),
    Entry("ORA-01653", "Unable to extend table: tablespace is full", ("The datafiles reached their maximum size.", "Autoextend is off.", "The disk is full."),
          ("SELECT file_name, bytes, maxbytes, autoextensible FROM dba_data_files;",), "In Tablespaces, add a datafile or turn on autoextend, after checking free disk space."),
    Entry("ORA-01652", "Unable to extend temp segment", ("The temporary tablespace is too small for a sort or index build.",),
          ("SELECT * FROM dba_temp_free_space;",), "In Tablespaces, add a tempfile to the temporary tablespace, or let it grow."),
    Entry("ORA-39171", "Data Pump job is waiting for space", ("A tablespace is full during import. The job is paused, not failed.",),
          ("SELECT * FROM dba_resumable;",), "Add space in Tablespaces while the job waits. It continues by itself."),
    Entry("ORA-39094", "Parallel execution is not supported in this edition", ("More than one Data Pump worker was requested on Standard Edition.",),
          ("SELECT banner FROM v$version;",), "Set Parallel workers to 1. Parallel Data Pump needs Enterprise Edition."),
    Entry("ORA-12514", "The listener does not know this service", ("The service name is wrong.", "The database is still starting: it registers within about a minute.", "The PDB is closed."),
          ("docker exec <container> lsnrctl status", "SELECT name, open_mode FROM v$pdbs;"), "Use one of the service names listed by the listener. For a PDB, use the PDB name."),
    Entry("ORA-12541", "No listener", ("The listener is not running.", "The port is wrong or not published by the container."),
          ("docker port <container>", "docker exec <container> lsnrctl status"), "Check the host port in the connection profile and that the container is running."),
    Entry("ORA-12154", "Could not resolve the connect identifier", ("The service or TNS alias does not exist.",),
          ("docker exec <container> cat /opt/oracle/product/*/*/network/admin/tnsnames.ora",), "Use host, port and service name in the profile instead of a TNS alias."),
    Entry("ORA-01017", "Invalid username or password", ("The password is wrong. Passwords are case-sensitive.", "A common user is used in a PDB, or the reverse."),
          (), "Correct the password in Connections. Several wrong attempts lock the account."),
    Entry("ORA-28000", "The account is locked", ("Too many wrong passwords.", "An administrator locked it."),
          ("SELECT username, account_status FROM dba_users;",), "Unlock it in Users and Schemas, and correct the password in every program that uses it."),
    Entry("ORA-28001", "The password has expired", ("The user's profile limits the password lifetime.",),
          ("SELECT username, expiry_date FROM dba_users;",), "Set a new password in Users and Schemas."),
    Entry("ORA-39002", "Invalid Data Pump operation", ("The next error in the log says why: usually ORA-39070, ORA-39087 or a wrong option.",),
          (), "Read the lines after ORA-39002 in the job log."),
    Entry("ORA-39070", "Unable to open the log file", ("The folder behind the DIRECTORY object does not exist in the container.", "Oracle may not write there."),
          ("SELECT directory_name, directory_path FROM all_directories;",), "Check the dump folder mapping with 'Detect folder' in Connections."),
    Entry("ORA-39087", "Directory name is invalid", ("The DIRECTORY object does not exist, or the user has no rights on it.",),
          ("SELECT directory_name FROM all_directories;",), "Run the backup or restore from this application: it creates the DPDUMP directory. Otherwise grant READ, WRITE on it."),
    Entry("ORA-12899", "Value too large for column", ("Text from a single-byte database needs more bytes in AL32UTF8 (Khmer: 3 bytes per character).",),
          (), "Import the metadata first, enlarge the columns or change them to CHAR length, then import the data."),
    Entry("ORA-65096", "Invalid common user or role name", ("A normal user is being created in the root container (CDB$ROOT).",),
          ("SELECT SYS_CONTEXT('USERENV','CON_NAME') FROM dual;",), "Connect to the pluggable database (for example ORCLPDB1) and create the user there."),
    Entry("SP2-0750", "SQL*Plus is not available", ("ORACLE_HOME is not set, or this image has no SQL*Plus.",),
          ("docker exec <container> bash -lc 'command -v sqlplus'",), "Use an image that contains the full database software.", r"SP2-0750|SP2-0667|sqlplus: (command )?not found"),
    Entry("DOCKER-ENGINE", "The Docker engine is not available", ("Docker Desktop is not running or is still starting.", "WSL2 has a problem."),
          ("docker version", "wsl --status"), "Start Docker Desktop and wait until it says 'Engine running'.",
          r"docker daemon|dockerDesktopLinuxEngine|docker_engine|engine did not answer"),
    Entry("DOCKER-PORT", "The port is already in use", ("Another container or program uses the host port.",),
          ("Get-NetTCPConnection -LocalPort <port> -State Listen",), "Choose another host port. The Create Container wizard suggests free ones.",
          r"port is already allocated|ports are not available|address already in use"),
    Entry("DOCKER-MOUNT", "The folder mapping is not valid", ("The Windows folder does not exist.", "Docker Desktop is waiting for permission to share the folder.", "The container path is not absolute."),
          ("docker inspect <container>",), "Check the folder, and Docker Desktop > Settings > Resources > File sharing.",
          r"invalid mount|bind source path does not exist|mounts denied|invalid volume specification"),
    Entry("INIT-FAILED", "Database initialization failed", ("Not enough memory or disk space.", "Database files on a Windows folder that Oracle cannot use.", "An unsuitable password or SID."),
          ("docker logs --tail 200 <container>",), "Read the first error in the log. If the files are on a Windows folder, create the container again with a Docker volume.",
          r"DATABASE SETUP WAS NOT SUCCESSFUL|\[FATAL\]|DBT-\d{5}"),
    Entry("MEMORY", "Not enough memory", ("The container limit is below 2 GB.", "Docker or Windows has no free memory.", "The container was stopped by the system (exit code 137)."),
          ("docker stats --no-stream",), "Raise the memory limit of the container, or close other programs.",
          r"doesn't have enough memory|ORA-27102|ORA-00845|ORA-04031|OOMKilled"),
    Entry("DISK", "Not enough disk space", ("The Windows drive or Docker's virtual disk is full.",), ("docker system df",),
          "Free space on the drive. Do not delete database files or archive logs by hand.", r"no space left on device|ORA-27072|There is not enough space"),
    Entry("PERMISSION", "Permission denied on a folder", ("The oracle user (54321) in the container may not write to the mapped folder.", "Windows protects the folder."),
          ("docker exec <container> ls -ld /opt/oracle/oradata",), "Use a folder outside Program Files and Users of other people, or a Docker volume.",
          r"permission denied|ORA-27040|ORA-27086|Access is denied"),
    Entry("CHARSET", "The character set is not supported here", ("The name is misspelled, or this Oracle version does not have it.", "A pluggable database cannot use another character set than its container database in 12.1.",
                     "The program that connects uses a character set that the thin driver does not know."),
          ("SELECT parameter, value FROM nls_database_parameters WHERE parameter LIKE '%CHARACTERSET';", "SELECT value FROM v$nls_valid_values WHERE parameter = 'CHARACTERSET';"),
          "Create new databases with AL32UTF8. The character set of an existing database is not changed: move its data with a full backup and a restore into a new database.",
          r"ORA-12712|ORA-12714|ORA-12715|ORA-12716|ORA-12703|ORA-12705|ORA-65116|ORA-65119|DPY-3012|character set \S* ?is not supported"),
    Entry("NOT-OPEN", "The database is not open", ("It is mounted but not open.", "The pluggable database is closed."),
          ("SELECT name, open_mode FROM v$pdbs;",), "Restart the container. If it stays closed, read the alert log.", r"ORA-01109|ORA-01033|ORA-01507"),
]


def explain(text: str) -> List[Entry]:
    """Entries that match a log or message, in the order they appear in it."""
    hits = []
    for e in CATALOG:
        m = re.search(e.pattern or re.escape(e.code), text, re.I)
        if m:
            hits.append((m.start(), e))
    return [e for _, e in sorted(hits, key=lambda h: h[0])]


def unknown_codes(text: str) -> List[str]:
    known = {e.code for e in explain(text)}
    return [c for c in dict.fromkeys(re.findall(r"\b(?:ORA|LRM|UDE|UDI|SP2)-\d{4,5}\b", text)) if c not in known]


def run_checks(docker: DockerService, profile: Dict[str, Any]) -> List[Dict[str, str]]:
    """Read-only checks, from the engine to the database. Stops where a failure makes the rest meaningless."""
    out: List[Dict[str, str]] = []

    def add(title, status, detail):
        out.append({"check": title, "status": status, "detail": str(detail)})
        return status == "ok"

    name = (profile.get("container") or "").strip()
    if name:
        info = docker.engine_info()
        if not add("Docker engine", "ok" if info["running"] else "fail", info.get("version") or info["error"]):
            return out
        status, msg = docker.check_container_status(name)
        if status == "not_found":
            add("Container", "fail", msg)
            return out
        box = docker.container(name)
        if not add("Container", "ok" if status == "running" else "fail",
                   f"{name} is {status}" + (f" (exit code {box['exit_code']})" if status == "exited" else "")):
            _, log, err = docker.run_docker_command(["logs", "--tail", "300", name], timeout=20)
            for e in explain(log + "\n" + err):
                add(f"Container log: {e.code}", "fail", e.title)
            return out
        if box["storage"] == "container":
            add("Database storage", "warning", "The database files are inside the container. Removing the container deletes the database.")
        add("Published port", "ok" if any(p[1] == int(profile.get("port") or 0) for p in box["ports"]) else "warning",
            box["ports_text"] or "No port is published")
        code, text, _ = docker.run_docker_command(["exec", name, "bash", "-lc", "df -Pk /opt/oracle 2>/dev/null | tail -1; command -v sqlplus"], timeout=20)
        m = re.search(r"(\d+)%", text)
        add("Disk inside Docker", "ok" if m and int(m.group(1)) < 90 else "warning", f"{m.group(1)}% used" if m else "Unknown")
        add("SQL*Plus", "ok" if "sqlplus" in text else "warning", "Available" if "sqlplus" in text else "Not found in the container")
        _, lsn, err = docker.run_docker_command(["exec", name, "bash", "-lc", "lsnrctl status 2>&1"], timeout=30)
        add("Listener", "ok" if 'has 1 instance' in lsn or "Service " in lsn else "fail",
            ", ".join(dict.fromkeys(re.findall(r'Service "([^"]+)"', lsn))) or "Not ready")
        if profile.get("windows_dump_path"):
            ok, _, msg = docker.resolve_dump_mount(name, profile["windows_dump_path"])
            add("Dump folder mapping", "ok" if ok else "warning", msg)
    try:
        info = ora.check(profile)
        add("Oracle login", "ok", f"{profile.get('username')} · Oracle {info['version']} · {info['open_mode']}")
        with ora.session(profile) as s:
            for title, status, detail in ora.health(s)["checks"]:
                add(title, status, detail)
    except (ora.OracleError, ValueError) as e:
        add("Oracle login", "fail", e)
    return out
