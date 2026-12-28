"""
Back up a database on another server, using only the normal Oracle connection.
Data Pump (DBMS_DATAPUMP) writes the dump into an Oracle DIRECTORY of that server; the file is then read
through the connection, saved on this computer and removed from the server.
"""

import datetime
import gzip
import hashlib
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List

from app.core.jobs import Job, JobFailed
from app.security.validate import ident
from app.services import oracle_service as ora
from app.services import remote_restore as rr
from app.utils import format_bytes

RESERVE = 200 * 1024 ** 2    # disk space that stays free on this computer


def plan(o: Dict[str, Any], user: str = "") -> Dict[str, Any]:
    """Options of the Back Up page as DBMS_DATAPUMP settings. Raises ValueError with a message for the user."""
    mode, names = (o.get("mode") or "FULL").upper(), [n.strip() for n in (o.get("target") or "").split(",") if n.strip()]
    out: Dict[str, Any] = {"mode": mode, "filters": [], "remaps": [], "parameters": [], "schemas": [], "parallel": 1, "version": ""}
    if mode == "FULL":
        pass
    elif not names:
        raise ValueError("Choose at least one schema to back up." if mode == "SCHEMA" else "Choose at least one table to back up.")
    elif mode == "SCHEMA":
        out["schemas"] = [ident(n, "schema name") for n in names]
        out["filters"].append(("SCHEMA_EXPR", rr._in(out["schemas"])))
    elif mode == "TABLES":
        parts = [n.split(".", 1) for n in names]
        out["schemas"], out["mode"] = sorted({ident(p[0] if len(p) == 2 else user, "schema name") for p in parts}), "TABLE"
        if len(out["schemas"]) > 1:
            raise ValueError("Back up the tables of one schema at a time on another server.")
        out["filters"] += [("SCHEMA_EXPR", rr._in(out["schemas"])), ("NAME_EXPR", rr._in([ident(p[-1], "table name") for p in parts]))]
    else:
        raise ValueError(f"Unknown kind of backup: {mode}")
    if int(o.get("parallel") or 1) > 1 or o.get("filesize"):
        raise ValueError("Several workers and split files are not available for a database on another server.")
    comp = (o.get("compression") or "").upper()
    if comp not in ("", "GZIP", "ORACLE_NATIVE", "METADATA_ONLY"):
        raise ValueError("Choose GZIP, no compression or Oracle's own compression for a database on another server.")
    out["gzip"] = comp == "GZIP"
    if comp in ("ORACLE_NATIVE", "METADATA_ONLY"):
        out["parameters"].append(("COMPRESSION", "ALL" if comp == "ORACLE_NATIVE" else comp))
    content = (o.get("content") or "ALL").upper()
    if content == "METADATA_ONLY":
        out["data_filters"] = [("INCLUDE_ROWS", 0)]
    elif content == "DATA_ONLY":
        out["parameters"].append(("INCLUDE_METADATA", 0))
    if o.get("consistent") and content != "METADATA_ONLY":
        out["parameters"].append(("FLASHBACK_TIME", "SYSTIMESTAMP"))
    out["filters"] += rr.type_filters(o)
    if version := str(o.get("version") or "").strip().upper():
        if not re.fullmatch(r"[\d.]+|COMPATIBLE|LATEST", version):
            raise ValueError("The version must look like 12.2.")
        out["version"] = version
    return out


def download(job: Job, s: ora.Session, profile: Dict[str, Any], directory: str, name: str, target: Path, packed: bool) -> str:
    """Save a file of the server on this computer and return its SHA-256. An incomplete file never gets the final name."""
    size = rr.remote_size(s, directory, name)
    if not size:
        raise JobFailed(f"The server did not write {name}.")
    free = shutil.disk_usage(target.parent).free
    if free < size + RESERVE:
        raise JobFailed(f"Not enough space in {target.parent}: the dump has {format_bytes(size)}, {format_bytes(free)} are free.")
    part, digest, done = target.with_name(target.name + ".part"), hashlib.sha256(), 0
    try:
        with open(part, "xb") as raw:
            out = gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6) if packed else raw
            for block in rr.read_blocks(s, directory, name, job, profile):
                job.check_cancel()
                out.write(block)
                digest.update(block)
                done += len(block)
                job.progress = 100.0 * done / size
            if packed:
                out.close()
            raw.flush()
            os.fsync(raw.fileno())
        if done != size:
            raise JobFailed(f"The copy is not complete: {done} of {size} bytes arrived.")
        # What is on the disk is read again: a full or failing disk must not look like a good backup
        again = hashlib.sha256()
        with (gzip.open(part) if packed else open(part, "rb")) as f:
            while block := f.read(rr.CHUNK):
                job.check_cancel()
                again.update(block)
        if again.digest() != digest.digest():
            raise JobFailed("The saved file does not match the data that arrived. Check the disk.")
        if target.exists():
            raise JobFailed(f"{target.name} already exists. Nothing was overwritten.")
        part.rename(target)
    finally:
        part.unlink(missing_ok=True)
    return digest.hexdigest()


def backup(job: Job, profile: Dict[str, Any], directory: str, folder: str, options: Dict[str, Any], allow_plain: bool = False) -> str:
    """folder: where the dump is saved on this computer. Returns the path of the backup."""
    try:
        p, directory = plan(options, profile.get("username", "")), ident(directory, "directory name")
    except ValueError as e:
        raise JobFailed(str(e))
    home = Path(folder or "")
    if not folder or not home.is_dir():
        raise JobFailed("Choose an existing folder on this computer for the backup.")
    now = datetime.datetime.now()
    prefix = re.sub(r"[^A-Za-z0-9_]", "_", options.get("prefix") or "ORACLE_BACKUP").upper()
    base = f"{prefix}_{now:%Y%m%d_%H%M%S}"
    there = f"TUFU_{now:%Y%m%d_%H%M%S}_{os.getpid() % 10000}"
    dump, log = f"{there}.DMP", f"{there}.LOG"
    target = home / (base + (".DMP.gz" if p["gzip"] else ".DMP"))
    ours: List[str] = []
    try:
        with ora.session(profile, rr.CALL_TIMEOUT) as s:
            job.status("1/3 Checking the server")
            rr.check_private(job, s, profile, allow_plain)
            if not any(d["name"] == directory for d in rr.directories(s)):
                raise JobFailed(f"The folder {directory} does not exist on the server, or {profile.get('username')} may not use it.")
            me = (s.value("SELECT USER FROM dual") or "").upper()
            full = s.value("SELECT COUNT(*) FROM session_roles WHERE role IN ('EXP_FULL_DATABASE','DATAPUMP_EXP_FULL_DATABASE')")
            if not full and p["schemas"] != [me]:
                raise JobFailed(f"{me} may only back up its own schema. For anything else, connect as a user with the role DATAPUMP_EXP_FULL_DATABASE.")
            for x in p["schemas"]:
                if not s.value("SELECT COUNT(*) FROM all_users WHERE username = :u", u=x):
                    raise JobFailed(f"The schema {x} does not exist in this database.")
            job.status("2/3 Exporting on the server", 0)
            ours += [dump, log]
            state = rr.run_pump(job, s, "EXPORT", p, directory, [dump], log)
            if state != "COMPLETED":
                raise JobFailed(f"The export ended with the state {state}. See the log.")
            if any(re.match(r"\s*ORA-\d{5}", x) for x in job.lines):
                job.warn("Data Pump reported errors. Read the log before you rely on this backup.")
            job.status("3/3 Copying the dump to this computer", 0)
            digest = download(job, s, profile, directory, dump, target, p["gzip"])
            job.log(f"Saved {target} ({format_bytes(target.stat().st_size)})")
            job.log(f"SHA-256 of the dump{' (unpacked)' if p['gzip'] else ''}: {digest}")
            return str(target)
    except ora.OracleError as e:
        raise JobFailed(rr.explain_access(str(e), directory, profile))
    finally:
        rr._clean(job, profile, directory, ours)
