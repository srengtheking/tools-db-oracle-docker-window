"""
Restore a dump into a database on another server, using only the normal Oracle connection.
The dump is written to an Oracle DIRECTORY of that server with UTL_FILE and imported with DBMS_DATAPUMP,
so no shared folder, Docker or Oracle Client is needed. Files this module uploads are removed again at the end.
"""

import datetime
import gzip
import os
import re
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import oracledb

from app.core.jobs import Job, JobFailed
from app.logger import logger
from app.restore_manager import RestoreManager
from app.security.validate import file_name, generate_password, ident, literal, oracle_password
from app.services import oracle_service as ora
from app.utils import format_bytes

CHUNK = 4 * 1024 * 1024
CALL_TIMEOUT = 900   # seconds for one call: a slow network needs time for a 4 MB block
STOP_TIMEOUT = 20
_NOT_FOR_DUMPS = re.compile(r"^(ORACLE_|OPATCH_|XML|XSD|SDO_|JAVA\$|DBMS_|ORACLECLRDIR|PREUPGRADE_|DATAPATCH)")


def is_remote(profile: Dict[str, Any]) -> bool:
    """A connection without a container on this computer."""
    return not (profile.get("container") or "").strip()


def directories(s: ora.Session) -> List[Dict[str, Any]]:
    rows = [r for r in s.rows("SELECT directory_name AS name, directory_path AS path FROM all_directories ORDER BY directory_name")
            if not _NOT_FOR_DUMPS.match(r["name"])]
    return sorted(rows, key=lambda r: r["name"] not in ("DPDUMP", "DATA_PUMP_DIR"))


# ---- options -------------------------------------------------------------

def _in(names: Sequence[str]) -> str:
    return "IN (" + ",".join(literal(n) for n in names) + ")"


def _pairs(text: str, what: str) -> List[Tuple[str, str]]:
    return [tuple(ident(x, what) for x in p.split(":", 1)) for p in text.split(",") if p]


def plan(o: Dict[str, Any], user: str = "") -> Dict[str, Any]:
    """Turn the options of the Restore page into DBMS_DATAPUMP settings. Raises ValueError with a message for the user."""
    mode = (o.get("mode") or "FULL").upper()
    out: Dict[str, Any] = {"mode": "FULL", "filters": [], "remaps": [], "parameters": [], "schemas": [],
                           "parallel": int(o.get("parallel") or 1)}
    if o.get("drop_schema_before_restore"):
        raise ValueError("Dropping a schema first is not available for a database on another server.\n"
                         "Drop the user on the Users page, or restore under a new name with 'Rename schema'.")
    if (o.get("remap_datafile") or "").strip():
        raise ValueError("'Remap datafile' is not available for a database on another server.")
    if o.get("disable_constraints"):
        raise ValueError("'Disable constraints while loading data' is not available for a database on another server.")
    if mode == "SCHEMA":
        out["schemas"] = [ident(x, "schema name") for x in (o.get("schemas") or "").split(",") if x.strip()]
        if not out["schemas"]:
            raise ValueError("Enter the schemas to restore.")
        out["mode"] = "SCHEMA"
        out["filters"].append(("SCHEMA_EXPR", _in(out["schemas"])))
    elif mode == "TABLES":
        tables = [t.strip().split(".", 1) for t in (o.get("tables") or "").split(",") if t.strip()]
        if not tables:
            raise ValueError("Enter at least one table to restore.")
        owners = {ident(t[0], "schema name") if len(t) == 2 else ident(user, "schema name") for t in tables}
        if len(owners) > 1:
            raise ValueError("Restore the tables of one schema at a time on another server.")
        out["schemas"], out["mode"] = sorted(owners), "TABLE"
        out["filters"] += [("SCHEMA_EXPR", _in(out["schemas"])), ("NAME_EXPR", _in([ident(t[-1], "table name") for t in tables]))]
    out["schema_map"] = _pairs(RestoreManager.sanitize_remap_schema(o.get("remap_schema_old", ""), o.get("remap_schema_new", "")), "schema name")
    out["remaps"] += [("REMAP_SCHEMA", a, b) for a, b in out["schema_map"]]
    out["remaps"] += [("REMAP_TABLESPACE", a, b) for a, b in _pairs(
        RestoreManager.sanitize_remap_tablespace(o.get("remap_tbs_old", ""), o.get("remap_tbs_new", "")), "tablespace name")]
    if bad := [b for _, b in out["schema_map"] if b in RestoreManager._SYSTEM_SCHEMAS]:
        raise ValueError(f"{bad[0]} belongs to Oracle. Restore into another schema.")
    action = (o.get("table_exists_action") or "SKIP").upper()
    if action not in ("SKIP", "APPEND", "TRUNCATE", "REPLACE"):
        raise ValueError(f"Unknown action for existing tables: {action}")
    out["parameters"].append(("TABLE_EXISTS_ACTION", action))
    content = (o.get("content") or "ALL").upper()
    if content == "METADATA_ONLY":
        out["parameters"].append(("INCLUDE_ROWS", 0))
    elif content == "DATA_ONLY":
        out["parameters"].append(("INCLUDE_METADATA", 0))
    out["filters"] += type_filters(o)
    return out


def type_filters(o: Dict[str, Any]) -> List[Tuple[str, str]]:
    """'Include only' and 'Exclude' as object types."""
    types = {}
    for key in ("include", "exclude"):
        types[key] = [x.strip().upper() for x in re.split(r"[;,]", o.get(key) or "") if x.strip()]
        if any(not re.fullmatch(r"[A-Z_/]+", x) for x in types[key]):
            raise ValueError(f"On another server, '{key.capitalize()}' accepts object types only, for example TABLE, VIEW.")
    if types["include"] and types["exclude"]:
        raise ValueError("Use either 'Include only' or 'Exclude', not both.")
    if o.get("skip_statistics") and not types["include"]:
        types["exclude"].append("STATISTICS")
    return [(f"{key.upper()}_PATH_EXPR", _in(names)) for key, names in types.items() if names]


def describe(p: Dict[str, Any]) -> str:
    lines = [f"MODE={p['mode']}", f"PARALLEL={p['parallel']}"] + [f"{k}={v}" for k, v in p["parameters"]]
    return "\n".join(lines + [f"{k} {v}" for k, v in p["filters"]] + [f"{k}={a}:{b}" for k, a, b in p["remaps"]])


# ---- files on the server ---------------------------------------------------

_WRITE = """DECLARE f UTL_FILE.FILE_TYPE; n INTEGER := DBMS_LOB.GETLENGTH(:data); p INTEGER := 1;
BEGIN
  f := UTL_FILE.FOPEN(:dir, :name, :open_mode, 32767);
  WHILE p <= n LOOP
    UTL_FILE.PUT_RAW(f, DBMS_LOB.SUBSTR(:data, 32767, p), TRUE);
    p := p + 32767;
  END LOOP;
  UTL_FILE.FCLOSE(f);
EXCEPTION WHEN OTHERS THEN
  IF UTL_FILE.IS_OPEN(f) THEN UTL_FILE.FCLOSE(f); END IF;
  RAISE;
END;"""

# UTL_FILE.FSEEK fails with ORA-29283 beyond the first blocks of a binary file, so files are read as BFILE
_READ = """DECLARE f BFILE := BFILENAME(:dir, :name); b BLOB; d INTEGER := 1; p INTEGER := :pos + 1; n INTEGER;
BEGIN
  DBMS_LOB.CREATETEMPORARY(b, TRUE);
  DBMS_LOB.FILEOPEN(f, DBMS_LOB.FILE_READONLY);
  n := LEAST(:amount, DBMS_LOB.GETLENGTH(f) - :pos);
  IF n > 0 THEN DBMS_LOB.LOADBLOBFROMFILE(b, f, n, d, p); END IF;
  DBMS_LOB.FILECLOSE(f);
  :data := b;
EXCEPTION WHEN OTHERS THEN
  IF DBMS_LOB.FILEISOPEN(f) = 1 THEN DBMS_LOB.FILECLOSE(f); END IF;
  RAISE;
END;"""


def remote_size(s: ora.Session, directory: str, name: str) -> Optional[int]:
    """Bytes, or None when the file does not exist."""
    with s.con.cursor() as cur:
        found, size = cur.var(int), cur.var(int)
        cur.execute("""DECLARE e BOOLEAN; n NUMBER; b BINARY_INTEGER;
            BEGIN UTL_FILE.FGETATTR(:dir, :name, e, n, b); :size_ := n; :found := CASE WHEN e THEN 1 ELSE 0 END; END;""",
                    dir=directory, name=name, size_=size, found=found)
        return int(size.getvalue() or 0) if found.getvalue() else None


def write_block(s: ora.Session, directory: str, name: str, data: bytes, first: bool):
    with s.con.cursor() as cur:
        cur.setinputsizes(data=oracledb.DB_TYPE_BLOB)
        cur.execute(_WRITE, data=data, dir=directory, name=name, open_mode="wb" if first else "ab")


# The network went away. Anything else, such as a full disk on the server, is a real error.
_LOST = re.compile(r"DPY-(4011|4024|1001|6005|6000)|ORA-(03113|03114|03135|12170|12537|12547|12571|12514|12541)")
WAITS = (2, 5, 10, 20, 30, 60)


def reconnect(job: Job, s: ora.Session, profile: Dict[str, Any], why: Exception):
    """Give the session a new connection after the network was lost. Raises the original error when that does not work."""
    if not profile or not _LOST.search(str(why)):
        raise why
    for i, wait in enumerate(WAITS, 1):
        job.log(f"The connection was lost. Trying again in {wait} s ({i} of {len(WAITS)}).")
        if job.stop_event.wait(wait):
            job.check_cancel()
        try:
            try:
                s.con.close()
            except oracledb.Error:
                pass
            s.con = ora.connect(profile)
            s.con.call_timeout = CALL_TIMEOUT * 1000
            job.log("Connected again. The copy goes on where it stopped.")
            return
        except ora.OracleError as e:
            if not _LOST.search(str(e)):
                raise
    raise why


def _settled_size(job: Job, s: ora.Session, directory: str, name: str) -> int:
    """The old server process may still be writing the last block it received."""
    last = None
    for _ in range(60):
        now = remote_size(s, directory, name) or 0
        if now == last:
            return now
        last = now
        if job.stop_event.wait(2):
            job.check_cancel()
    raise JobFailed("The file on the server keeps changing, although the connection was lost.")


def _send(job: Job, s: ora.Session, profile: Dict[str, Any], directory: str, name: str, block: bytes, done: int):
    """Append one block, also when the network fails in the middle of it."""
    got = 0
    while got < len(block):
        try:
            return write_block(s, directory, name, block[got:], done + got == 0)
        except oracledb.Error as e:
            while True:
                reconnect(job, s, profile, e)
                try:
                    got = _settled_size(job, s, directory, name) - done
                    break
                except oracledb.Error as again:
                    e = again
            if not 0 <= got <= len(block):
                raise JobFailed(f"The file on the server has an unexpected size after the connection was lost. Start the restore again.")


def check_private(job: Job, s: ora.Session, profile: Dict[str, Any], allowed: bool):
    """A dump holds the data in readable form, so it does not travel over a network unprotected without the user's consent."""
    if ora.is_this_computer(profile):
        return
    if ora.encrypted(s, profile):
        return job.log("The network connection is encrypted.")
    if not allowed:
        raise JobFailed("This connection is not encrypted, so the dump could be read on the way. Turn on 'Encrypted connection (TLS)' in Connections, "
                        "use a VPN or SSH tunnel, or confirm that you accept this network.")
    job.warn("The dump travels over a connection that is not encrypted. You accepted this.")


def explain_access(text: str, directory: str, profile: Dict[str, Any]) -> str:
    if re.search(r"ORA-(29280|29283|29289|22285|22288|06550|39070|39087)", text):
        text += (f"\n\nThe server refused access to the folder {directory}. Its administrator can allow it with:\n"
                 f"GRANT READ, WRITE ON DIRECTORY {directory} TO {profile.get('username')};\n"
                 f"GRANT EXECUTE ON UTL_FILE TO {profile.get('username')};")
    return text


def read_blocks(s: ora.Session, directory: str, name: str, job: Optional[Job] = None, profile: Dict[str, Any] = None):
    pos, size = 0, remote_size(s, directory, name) or 0
    while pos < size:
        try:
            with s.con.cursor() as cur:
                data = cur.var(oracledb.DB_TYPE_BLOB)
                cur.execute(_READ, dir=directory, name=name, pos=pos, amount=CHUNK, data=data)
                lob = data.getvalue()
                block = lob.read() if lob is not None else b""
        except oracledb.Error as e:
            if job is None:
                raise
            reconnect(job, s, profile, e)
            continue
        if not block:
            return
        yield block
        pos += len(block)


def remove(s: ora.Session, directory: str, name: str):
    s.run("BEGIN UTL_FILE.FREMOVE(:dir, :name); END;", dir=directory, name=name)


@contextmanager
def open_dump(path: str):
    """(stream, function that tells how far it is in percent). .gz and .zip are unpacked while reading."""
    low, total = path.lower(), max(1, os.path.getsize(path))
    if low.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            members = [m for m in z.infolist() if m.filename.lower().endswith(".dmp")]
            if len(members) != 1:
                raise JobFailed(f"{Path(path).name} must contain exactly one .DMP file. It contains {len(members)}.")
            size = max(1, members[0].file_size)
            with z.open(members[0]) as f:
                yield f, lambda: 100.0 * f.tell() / size
    else:
        with open(path, "rb") as raw:
            if low.endswith(".gz"):
                with gzip.open(raw) as f:
                    yield f, lambda: 100.0 * raw.tell() / total
            else:
                yield raw, lambda: 100.0 * raw.tell() / total


def upload(job: Job, s: ora.Session, directory: str, path: str, name: str, profile: Dict[str, Any] = None) -> int:
    if remote_size(s, directory, name) is not None:
        raise JobFailed(f"{name} already exists on the server. Nothing was overwritten; start the restore again.")
    done = 0
    with open_dump(path) as (f, percent):
        while block := f.read(CHUNK):
            job.check_cancel()
            _send(job, s, profile, directory, name, block, done)
            done += len(block)
            job.progress = min(100.0, percent())
    if not done:
        raise JobFailed(f"{Path(path).name} is empty.")
    if (there := remote_size(s, directory, name)) != done:
        raise JobFailed(f"The copy on the server is not complete: {there} of {done} bytes arrived.")
    job.log(f"Uploaded {Path(path).name} ({format_bytes(done)}) to {directory} as {name}")
    return done


# ---- Data Pump on the server -----------------------------------------------

_STATUS = """DECLARE st ku$_Status; js VARCHAR2(30); le ku$_LogEntry; t VARCHAR2(32767); pct NUMBER; i BINARY_INTEGER;
BEGIN
  DBMS_DATAPUMP.GET_STATUS(:h, DBMS_DATAPUMP.KU$_STATUS_WIP + DBMS_DATAPUMP.KU$_STATUS_JOB_ERROR + DBMS_DATAPUMP.KU$_STATUS_JOB_STATUS,
                           :wait_, js, st);
  IF BITAND(st.mask, DBMS_DATAPUMP.KU$_STATUS_JOB_STATUS) != 0 THEN pct := st.job_status.percent_done; END IF;
  IF BITAND(st.mask, DBMS_DATAPUMP.KU$_STATUS_WIP) != 0 THEN le := st.wip;
  ELSIF BITAND(st.mask, DBMS_DATAPUMP.KU$_STATUS_JOB_ERROR) != 0 THEN le := st.error; END IF;
  IF le IS NOT NULL THEN
    i := le.FIRST;
    WHILE i IS NOT NULL LOOP
      t := SUBSTR(t || le(i).LogText || CHR(10), 1, 8000);
      i := le.NEXT(i);
    END LOOP;
  END IF;
  :state := js; :text := t; :pct := pct;
END;"""


def _status(s: ora.Session, handle: int, wait: int) -> Tuple[str, str, Optional[float]]:
    with s.con.cursor() as cur:
        state, text, pct = cur.var(str), cur.var(str, 32767), cur.var(float)
        cur.execute(_STATUS, h=handle, wait_=wait, state=state, text=text, pct=pct)
        return state.getvalue() or "", text.getvalue() or "", pct.getvalue()


def run_pump(job: Job, s: ora.Session, operation: str, p: Dict[str, Any], directory: str, dumps: Sequence[str],
             log_name: str, sql_name: str = "", quiet: bool = False) -> str:
    """Run one job to its end and return its final state. A cancelled or failed job is stopped on the server too."""
    job.check_cancel()
    handle, state = None, ""
    try:
        with s.con.cursor() as cur:
            h = cur.var(int)
            cur.execute("BEGIN :h := DBMS_DATAPUMP.OPEN(:op, :md, NULL, :nm, :vr); END;", h=h, op=operation, md=p["mode"],
                        vr=p.get("version") or "COMPATIBLE",
                        nm=f"TUFU_{'EXP' if operation == 'EXPORT' else 'IMP'}_{datetime.datetime.now():%H%M%S%f}")
            handle = int(h.getvalue())
        add = "BEGIN DBMS_DATAPUMP.ADD_FILE(:h, :f, :d, NULL, DBMS_DATAPUMP.KU$_FILE_TYPE_{}); END;"
        for name in dumps:
            s.run(add.format("DUMP_FILE"), h=handle, f=name, d=directory)
        s.run(add.format("LOG_FILE"), h=handle, f=log_name, d=directory)
        if sql_name:
            s.run(add.format("SQL_FILE"), h=handle, f=sql_name, d=directory)
        for name, value in p["filters"]:
            s.run("BEGIN DBMS_DATAPUMP.METADATA_FILTER(:h, :n, :v); END;", h=handle, n=name, v=value)
        for name, old, new in p["remaps"]:
            s.run("BEGIN DBMS_DATAPUMP.METADATA_REMAP(:h, :n, :o, :v); END;", h=handle, n=name, o=old, v=new)
        for name, value in p["parameters"]:
            s.run("BEGIN DBMS_DATAPUMP.SET_PARAMETER(:h, :n, :v); END;", h=handle, n=name, v=value)
        for name, value in p.get("data_filters", ()):
            s.run("BEGIN DBMS_DATAPUMP.DATA_FILTER(:h, :n, :v); END;", h=handle, n=name, v=value)
        if p["parallel"] > 1:
            s.run("BEGIN DBMS_DATAPUMP.SET_PARALLEL(:h, :n); END;", h=handle, n=p["parallel"])
        try:
            s.run("BEGIN DBMS_DATAPUMP.START_JOB(:h); END;", h=handle)
        except oracledb.DatabaseError as e:
            if "ORA-31627" not in str(e):   # "API call succeeded but more information is available": the job runs
                raise
        polls = 0
        while state not in ("COMPLETED", "STOPPED"):
            # Oracle can hang for minutes when a job is stopped while it is still starting
            if polls >= 2 and state == "EXECUTING":
                job.check_cancel()
            state, text, pct = _status(s, handle, 2)
            polls += 1
            if pct is not None and not quiet:
                job.progress = float(pct)
            for line in text.splitlines():
                if line.strip() and not quiet:
                    job.log(line)
        return state
    except BaseException as e:
        detail = ""
        if handle is not None and state not in ("COMPLETED", "STOPPED"):
            if isinstance(e, oracledb.Error):
                try:   # "ORA-39001: invalid argument value" alone says nothing: the reason is in the job's status
                    detail = _status(s, handle, 0)[1]
                except oracledb.Error:
                    pass
            s.con.call_timeout = STOP_TIMEOUT * 1000
            try:
                s.run("BEGIN DBMS_DATAPUMP.STOP_JOB(:h, 1, 0, 0); END;", h=handle)
                job.log("The job on the server was stopped." + (" What it had already imported stays in the target schema." if operation == "IMPORT" else ""))
            except oracledb.Error as x:
                if s.con.is_healthy() and "ORA-31626" in str(x):   # it ended by itself in the meantime
                    job.log("The job on the server had already ended.")
                elif re.search(r"DPY-4024|DPY-4011|ORA-01013|ORA-3136", str(x)):
                    job.warn("Oracle accepted the stop but still waits for its worker process. The job on the server normally ends within a few minutes. "
                             "Check dba_datapump_jobs before you start it again.")
                else:
                    job.warn(f"The job on the server could not be stopped: {ora.clean_error(x)}")
        if isinstance(e, oracledb.Error):
            lines = (ora.clean_error(e) + "\n" + logger.scrub(detail)).splitlines()   # ORA-06512 only names Oracle's own code lines
            raise JobFailed("\n".join(dict.fromkeys(x.strip() for x in lines if x.strip() and not x.startswith("ORA-06512"))))
        raise


def schemas_in_ddl(blocks) -> List[str]:
    """Same rule as the local restore: CREATE USER names, else the owners of the objects."""
    users: Set[str] = set()
    owners: Set[str] = set()
    tail = ""
    for block in blocks:
        text = tail + block.decode("utf-8", "replace")
        users |= set(re.findall(r'CREATE USER "([^"]+)"', text))
        owners |= set(re.findall(
            r'CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?(?:UNIQUE )?'
            r'(?:TABLE|VIEW|SEQUENCE|PACKAGE|PROCEDURE|FUNCTION|TRIGGER|TYPE|SYNONYM|INDEX)(?: BODY)? "([^"]+)"\.', text))
        tail = text[-300:]
    return sorted((users or owners) - RestoreManager._SYSTEM_SCHEMAS)


def _create_user(job: Job, s: ora.Session, name: str, password: str, dba: bool):
    if s.value("SELECT SYS_CONTEXT('USERENV','CON_NAME') FROM dual") == "CDB$ROOT" and not name.startswith("C##"):
        raise JobFailed(f"The connection goes to the root container (CDB$ROOT), where the user {name} cannot be created. "
                        "Use the service name of a pluggable database in Connections.")
    given, password = bool(password), oracle_password(password or generate_password())
    logger.register_secret(password)
    s.run(f'CREATE USER {ident(name, "username")} IDENTIFIED BY "{password}"')
    s.run(f"GRANT CONNECT, RESOURCE, UNLIMITED TABLESPACE{', DBA' if dba else ''} TO {ident(name, 'username')}")
    job.log(f"Created the user {name} " + ("with the password you entered." if given else "with a random password. Set a new one on the Users page."))


# ---- the whole restore -------------------------------------------------------

def restore(job: Job, profile: Dict[str, Any], directory: str, paths: Sequence[str], options: Dict[str, Any],
            on_server: Sequence[str] = (), allow_plain: bool = False) -> Dict[str, Any]:
    """paths: dump files on this computer. on_server: names of files that are already in the directory (never removed)."""
    try:
        ora.guard_change(profile, "The restore")
        p = plan(options, profile.get("username", ""))
        directory, on_server = ident(directory, "directory name"), [file_name(n) for n in on_server]
        if options.get("new_user_password"):
            logger.register_secret(options["new_user_password"])   # before anything can fail and write a log
            oracle_password(options["new_user_password"])
    except (ValueError, ora.OracleError) as e:
        raise JobFailed(str(e))
    if not paths and not on_server:
        raise JobFailed("Choose a dump file.")
    stamp = f"TUFU_{datetime.datetime.now():%Y%m%d_%H%M%S}_{os.getpid() % 10000}"
    log_name, sql_name, check_log = f"{stamp}.LOG", f"{stamp}.SQL", f"{stamp}_CHECK.LOG"
    names = [f"{stamp}_{i:02}.DMP" for i in range(1, len(paths) + 1)]
    ours: List[str] = []
    try:
        with ora.session(profile, CALL_TIMEOUT) as s:
            job.status("1/5 Checking the server")
            row = next((d for d in directories(s) if d["name"] == directory), None)
            if not row:
                raise JobFailed(f"The folder {directory} does not exist on the server, or {profile.get('username')} may not use it.")
            full = s.value("SELECT COUNT(*) FROM session_roles WHERE role IN ('IMP_FULL_DATABASE','DATAPUMP_IMP_FULL_DATABASE')")
            me = (s.value("SELECT USER FROM dual") or "").upper()
            renamed = dict(p["schema_map"])

            def may_write(targets):
                if not full and targets != [me]:
                    raise JobFailed(f"{me} may only import into its own schema. To write to {', '.join(targets)}, connect as a user with the "
                                    "role DATAPUMP_IMP_FULL_DATABASE. Nothing was imported.")
            if p["schemas"]:
                may_write([renamed.get(x, x) for x in p["schemas"]])
            for n in on_server:
                if remote_size(s, directory, n) is None:
                    raise JobFailed(f"{n} was not found in {directory} ({row['path']}) on the server. Capital letters count on Linux.")
            job.log(f"Server folder: {directory} = {row['path']}")
            if paths:
                check_private(job, s, profile, allow_plain)
                job.status("2/5 Uploading the dump to the server", 0)
                for path, name in zip(paths, names):
                    ours.append(name)
                    upload(job, s, directory, path, name, profile)
            dumps = names + list(on_server)

            job.status("3/5 Reading which schemas are in the dump")
            ours += [sql_name, check_log]
            state = run_pump(job, s, "SQL_FILE", {"mode": "FULL", "filters": [], "remaps": [], "parameters": [], "parallel": 1},
                             directory, dumps, check_log, sql_name, quiet=True)
            found = schemas_in_ddl(read_blocks(s, directory, sql_name)) if state == "COMPLETED" else []
            if not found and not p["schemas"]:
                raise JobFailed("The dump does not say which schemas it contains, for example because it holds data only. "
                                "Choose 'Schemas' or 'Tables' and enter the names. Nothing was imported.")
            job.log(f"Schemas in the dump: {', '.join(found) or 'not listed (data only)'}")
            wanted = p["schemas"] or found
            missing = [x for x in dict.fromkeys(wanted + [a for a, _ in p["schema_map"]]) if x not in found]
            if found and missing:
                raise JobFailed(f"{', '.join(missing)} is not in this dump. It contains: {', '.join(found)}. Nothing was imported.")
            targets = list(dict.fromkeys(renamed.get(x, x) for x in wanted))
            may_write(targets)
            job.check_cancel()

            job.status("4/5 Preparing the target schemas")
            for t in targets:
                if s.value("SELECT COUNT(*) FROM all_users WHERE username = :u", u=t):
                    job.log(f"{t} already exists on the server.")
                else:
                    _create_user(job, s, t, options.get("new_user_password", ""), bool(options.get("new_user_dba")))

            job.status("5/5 Importing on the server", 0)
            ours.append(log_name)
            state = run_pump(job, s, "IMPORT", p, directory, dumps, log_name)
            if state != "COMPLETED":
                raise JobFailed(f"The import ended with the state {state}. See the log.")
            # ORA-31684 for USER is expected: the target user exists before the import
            if [x for x in job.lines if re.match(r"\s*ORA-\d{5}", x) and not re.match(r"\s*ORA-31684: Object type USER", x)]:
                job.warn("The import finished with errors. Press 'Explain errors' in Job History to see what they mean.")
            for t in targets:
                n = ora.object_counts(s, t)
                bad = s.value("SELECT COUNT(*) FROM all_objects WHERE owner=:o AND status='INVALID'", o=t)
                job.log(f"{t}: {n.get('TABLE', 0)} tables, {sum(n.values())} objects, {bad} invalid")
                if bad:
                    job.warn(f"{t} has {bad} invalid object(s).")
            return {"schemas": targets}
    except ora.OracleError as e:
        raise JobFailed(explain_access(str(e), directory, profile))
    finally:
        _clean(job, profile, directory, ours)


def _clean(job: Job, profile: Dict[str, Any], directory: str, names: Sequence[str]):
    """Remove only files this run created. Uses a new connection, because the old one may be broken."""
    if not names:
        return
    left = list(names)
    try:
        with ora.session(profile, 120) as s:
            for n in names:
                try:
                    if remote_size(s, directory, n) is not None:
                        remove(s, directory, n)
                    left.remove(n)
                except oracledb.Error as e:
                    logger.warning(f"{n}: {ora.clean_error(e)}")
    except ora.OracleError as e:
        logger.warning(str(e))
    if left:
        job.warn(f"These temporary files may still be in {directory} on the server and can be deleted there: {', '.join(left)}")
    else:
        job.log("The temporary files on the server were removed.")
