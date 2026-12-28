"""Direct Oracle connections with python-oracledb, and every query the pages use."""

import datetime
import re
import threading
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import oracledb

from app.logger import logger
from app.security.validate import ident, literal, oracle_password, quoted

oracledb.defaults.fetch_lobs = False
_thick_lock = threading.Lock()


class OracleError(Exception):
    pass


def enable_thick(client_dir: str) -> str:
    """Use an installed Oracle Client. Needed only for databases older than 12.1 or special encryption."""
    with _thick_lock:
        try:
            oracledb.init_oracle_client(lib_dir=client_dir or None)
            return "Thick mode is on."
        except Exception as e:
            raise OracleError(f"The Oracle Client could not be loaded: {e}")


def dsn(profile: Dict[str, Any]) -> str:
    host = (profile.get("host") or "localhost").strip()
    port, name = int(profile.get("port") or 1521), (profile.get("service") or "").strip()
    kind = "sid" if profile.get("connect_by") == "SID" else "service_name"
    text = oracledb.makedsn(host, port, **{kind: name})
    return text.replace("(PROTOCOL=TCP)", "(PROTOCOL=TCPS)") if is_tls(profile) else text


def is_tls(profile: Dict[str, Any]) -> bool:
    return str(profile.get("protocol") or "").upper() == "TCPS"


def _tls(profile: Dict[str, Any]) -> Dict[str, Any]:
    """The server's certificate and name are always checked: encryption without that can be read by whoever sits in between."""
    if not is_tls(profile):
        return {}
    wallet = (profile.get("wallet") or "").strip()
    return {"ssl_server_dn_match": True, **({"wallet_location": wallet} if wallet else {})}


# Credentials the database refused. They are not sent again until they change or the user tests them:
# a page that refreshes itself could otherwise lock the account (FAILED_LOGIN_ATTEMPTS).
# Only test() forgets a refusal, and only a button of the user may call it. Everything automatic uses check() or session().
_refused: Dict[Any, str] = {}
_accepted: set = set()
_logins: Dict[Any, threading.Lock] = {}
_logins_lock = threading.Lock()
LOGIN_REFUSED = re.compile(r"ORA-(01017|28000|28001)")      # wrong password, locked account, expired password


def _login_key(profile: Dict[str, Any]):
    return dsn(profile), str(profile.get("username", "")).upper(), profile.get("role"), hash(profile.get("password") or "")


def connect(profile: Dict[str, Any]):
    if not profile.get("password"):
        raise OracleError("No password is saved for this connection. Enter it in Connections.")
    try:
        key = _login_key(profile)
    except (ValueError, TypeError) as e:
        raise OracleError(str(e))
    if key in _accepted:
        return _connect(profile, key)
    # Pages that open together would all send the same wrong password. The first one finds out, the others wait for it
    with _logins_lock:
        turn = _logins.setdefault(key, threading.Lock())
    with turn:
        return _connect(profile, key)


def was_refused(profile: Dict[str, Any]) -> bool:
    """The database refused exactly this login before."""
    try:
        return _login_key(profile) in _refused
    except (ValueError, TypeError):
        return False


def _connect(profile: Dict[str, Any], key):
    if key in _refused:
        raise OracleError(_refused[key] + "\nNot tried again, so that the account is not locked. Correct the password, or press Test connection.")
    logger.register_secret(profile.get("password"))
    mode = oracledb.AUTH_MODE_SYSDBA if profile.get("role") == "SYSDBA" or profile.get(
        "username", "").upper() == "SYS" else oracledb.AUTH_MODE_DEFAULT
    try:
        con = oracledb.connect(user=profile.get("username"), password=profile.get("password"), dsn=dsn(profile),
                               mode=mode, tcp_connect_timeout=float(profile.get("timeout") or 10), **_tls(profile))
        con.autocommit = False
        _accepted.add(key)
        return con
    except (oracledb.Error, OSError, ValueError, TypeError) as e:
        text = clean_error(e)
        if LOGIN_REFUSED.search(text):
            _refused[key] = text
            _accepted.discard(key)
        raise OracleError(text)


def is_read_only(profile: Dict[str, Any]) -> bool:
    """Production connections are read-only until the user turns that off."""
    return bool(profile.get("read_only", profile.get("environment") == "Production"))


def guard_change(profile: Dict[str, Any], what: str = "This change") -> None:
    """Every service that changes a database calls this, so a missing check in the interface is not enough to do harm."""
    if is_read_only(profile):
        raise OracleError(f"{what} was refused: the connection '{profile.get('name') or profile.get('service') or ''}' is in read-only mode. "
                          "Turn that off in Connections first.")


def clean_error(e: Exception) -> str:
    text = logger.scrub(str(e))
    return re.sub(r"\n?Help: https?://\S+", "", text).strip()


@contextmanager
def session(profile: Dict[str, Any], timeout: int = 60) -> Iterator["Session"]:
    con = connect(profile)
    con.call_timeout = timeout * 1000
    current = Session(con)
    try:
        yield current
    except oracledb.Error as e:
        raise OracleError(clean_error(e))
    finally:
        try:
            current.con.close()     # not always the first connection: a long copy may have connected again
        except oracledb.Error:
            pass


class Session:
    def __init__(self, con):
        self.con = con

    def rows(self, sql: str, limit: int = 5000, **binds) -> List[Dict[str, Any]]:
        with self.con.cursor() as cur:
            cur.arraysize = min(limit, 500)
            cur.execute(sql, binds)
            names = [d[0].lower() for d in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchmany(limit)]

    def one(self, sql: str, **binds) -> Dict[str, Any]:
        rows = self.rows(sql, 1, **binds)
        return rows[0] if rows else {}

    def value(self, sql: str, **binds):
        return next(iter(self.one(sql, **binds).values()), None)

    def run(self, sql: str, **binds):
        with self.con.cursor() as cur:
            cur.execute(sql, binds)

    def optional(self, sql: str, **binds) -> Optional[List[Dict[str, Any]]]:
        """None when the user may not see this view, instead of failing the whole page."""
        try:
            return self.rows(sql, **binds)
        except oracledb.DatabaseError as e:
            if re.search(r"ORA-(00942|01031|02030)", str(e)):
                return None
            raise


# ---- database facts ----------------------------------------------------

def check(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Log in and read the facts. A login that was refused before is not sent again: for everything automatic."""
    with session(profile, 20) as s:
        return database_info(s)


def test(profile: Dict[str, Any]) -> Dict[str, Any]:
    """The user pressed a button to try this login, also when it was refused before. Never call it from a refresh."""
    try:
        _refused.pop(_login_key(profile), None)
    except (ValueError, TypeError):
        pass  # connect() explains it
    return check(profile)


def database_info(s: Session) -> Dict[str, Any]:
    info = {"version": s.con.version, "name": s.con.db_name or "", "open_mode": "", "uptime": "", "container": ""}
    for r in s.optional("SELECT name, open_mode, log_mode, database_role, cdb FROM v$database") or []:
        info.update(name=r["name"], open_mode=r["open_mode"], log_mode=r["log_mode"], role=r["database_role"], cdb=r["cdb"])
    for r in s.optional("SELECT instance_name, host_name, status, startup_time FROM v$instance") or []:
        info.update(instance=r["instance_name"], host=r["host_name"], status=r["status"], started=str(r["startup_time"]))
    info["container"] = s.value("SELECT SYS_CONTEXT('USERENV','CON_NAME') FROM dual") or ""
    if info["container"] not in ("", "CDB$ROOT"):   # a PDB has its own open mode
        for r in s.optional("SELECT open_mode FROM v$pdbs WHERE name = SYS_CONTEXT('USERENV','CON_NAME')") or []:
            info["open_mode"] = r["open_mode"]
    info.update(charset_info(s))
    return info


def charset_info(s: Session) -> Dict[str, str]:
    nls = {r["parameter"]: r["value"] for r in s.rows("SELECT parameter, value FROM nls_database_parameters")}
    return {"charset": nls.get("NLS_CHARACTERSET", ""), "ncharset": nls.get("NLS_NCHAR_CHARACTERSET", ""),
            "language": nls.get("NLS_LANGUAGE", ""), "territory": nls.get("NLS_TERRITORY", "")}


KHMER_SAMPLE = "សួស្តី ប្រទេសកម្ពុជា"


def khmer_round_trip(s: Session, text: str = KHMER_SAMPLE) -> Dict[str, Any]:
    """
    Send text to the server and convert it to the database and national character sets there.
    Uses SELECT only: no table is created and nothing is stored.
    """
    r = s.one("""SELECT TO_CHAR(TO_NCHAR(:t)) AS back, DUMP(TO_CHAR(TO_NCHAR(:t)), 1016) AS bytes,
                        LENGTH(TO_CHAR(TO_NCHAR(:t))) AS chars FROM dual""", t=text)
    n = s.one("SELECT TO_NCHAR(:t) AS back FROM dual", t=text)
    return {"sent": text, "varchar2": r["back"], "varchar2_ok": r["back"] == text, "bytes": r["bytes"],
            "nvarchar2": n["back"], "nvarchar2_ok": n["back"] == text, "chars": r["chars"]}


def charset_report(info: Dict[str, str]) -> List[Tuple[str, str]]:
    cs = info.get("charset", "")
    if cs in ("AL32UTF8", "UTF8"):
        out = [("ok", f"{cs} stores Khmer in VARCHAR2, CHAR and CLOB columns.")]
        if cs == "UTF8":
            out.append(("warning", "UTF8 is an old Unicode version. AL32UTF8 is recommended for new databases."))
        out.append(("info", "One Khmer character takes 3 bytes. VARCHAR2(30 BYTE) holds only 10 Khmer characters: "
                            "use VARCHAR2(30 CHAR). Imports from single-byte databases can fail with ORA-12899."))
        return out
    return [
        ("error", f"{cs} cannot store Khmer in VARCHAR2, CHAR or CLOB columns. Khmer text becomes '?' or '¿'."),
        ("info", "NVARCHAR2 and NCLOB columns still store Khmer because they use the national character set."),
        ("warning", "Text already saved as '?' cannot be recovered without the original data."),
        ("info", "Safe migration: 1) back up everything, 2) check the data with Oracle's Database Migration Assistant for "
                 "Unicode, 3) create a new AL32UTF8 database with the Create Container wizard, 4) move the schemas with "
                 "Schema Migration, 5) test with real Khmer text before switching."),
        ("warning", "Never change the character set of an existing database in place. This application will not do it."),
    ]


# ---- explorer ----------------------------------------------------------

OBJECT_TYPES = ["TABLE", "VIEW", "MATERIALIZED VIEW", "INDEX", "SEQUENCE", "PROCEDURE", "FUNCTION", "PACKAGE",
                "TRIGGER", "SYNONYM", "DATABASE LINK", "TYPE"]


def schemas(s: Session, include_oracle: bool = False) -> List[Dict[str, Any]]:
    rows = s.rows("SELECT username, created, oracle_maintained FROM all_users ORDER BY username")
    return [r for r in rows if include_oracle or r["oracle_maintained"] == "N"]


def object_counts(s: Session, owner: str) -> Dict[str, int]:
    return {r["object_type"]: r["n"] for r in s.rows(
        "SELECT object_type, COUNT(*) n FROM all_objects WHERE owner = :o GROUP BY object_type", o=owner)}


def objects(s: Session, owner: str, kind: str, limit: int = 5000) -> List[Dict[str, Any]]:
    return s.rows("""SELECT object_name, status, created, last_ddl_time FROM all_objects
                     WHERE owner = :o AND object_type = :k ORDER BY object_name""", limit, o=owner, k=kind)


def columns(s: Session, owner: str, table: str) -> List[Dict[str, Any]]:
    return s.rows("""SELECT c.column_id, c.column_name, c.data_type ||
        CASE WHEN c.char_used IS NOT NULL THEN '(' || c.char_length || DECODE(c.char_used,'C',' CHAR',' BYTE') || ')'
             WHEN c.data_precision IS NOT NULL THEN '(' || c.data_precision || ',' || c.data_scale || ')' END AS data_type,
        c.nullable, m.comments FROM all_tab_columns c
        LEFT JOIN all_col_comments m ON m.owner=c.owner AND m.table_name=c.table_name AND m.column_name=c.column_name
        WHERE c.owner=:o AND c.table_name=:t ORDER BY c.column_id""", o=owner, t=table)


def constraints(s: Session, owner: str, table: str) -> List[Dict[str, Any]]:
    return s.rows("""SELECT c.constraint_name, DECODE(c.constraint_type,'P','Primary key','R','Foreign key','U','Unique',
        'C','Check',c.constraint_type) AS kind, c.status,
        (SELECT LISTAGG(k.column_name, ', ') WITHIN GROUP (ORDER BY k.position) FROM all_cons_columns k
          WHERE k.owner=c.owner AND k.constraint_name=c.constraint_name) AS columns, c.r_constraint_name AS refers_to
        FROM all_constraints c WHERE c.owner=:o AND c.table_name=:t ORDER BY c.constraint_type, c.constraint_name""",
                  o=owner, t=table)


def table_page(s: Session, owner: str, table: str, page: int, size: int) -> Tuple[List[str], List[tuple]]:
    """One page of rows. The server skips the earlier pages; they are never sent to this computer."""
    with s.con.cursor() as cur:
        cur.arraysize = size
        cur.execute(f"SELECT * FROM {quoted(owner)}.{quoted(table)} OFFSET :skip ROWS FETCH NEXT :n ROWS ONLY",
                    skip=page * size, n=size)
        return [d[0] for d in cur.description], [tuple(show(v) for v in r) for r in cur.fetchall()]


def ddl(s: Session, owner: str, kind: str, name: str) -> str:
    names = {"MATERIALIZED VIEW": "MATERIALIZED_VIEW", "DATABASE LINK": "DB_LINK"}
    return str(s.value("SELECT DBMS_METADATA.GET_DDL(:k, :n, :o) FROM dual",
                       k=names.get(kind, kind), n=name, o=owner) or "").strip()


def show(v: Any) -> Any:
    """Value for a grid cell."""
    if isinstance(v, (bytes, bytearray)):
        return v[:40].hex().upper() + ("…" if len(v) > 40 else "")
    if isinstance(v, datetime.datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return v


# ---- users -------------------------------------------------------------

def users(s: Session) -> List[Dict[str, Any]]:
    sizes = {r["owner"]: r["b"] for r in s.optional("SELECT owner, SUM(bytes) b FROM dba_segments GROUP BY owner") or []}
    rows = s.rows("""SELECT username, account_status, default_tablespace, temporary_tablespace, created, expiry_date,
                     profile, oracle_maintained FROM dba_users ORDER BY oracle_maintained, username""")
    for r in rows:
        r["size"] = sizes.get(r["username"], 0)
    return rows


def user_privileges(s: Session, user: str) -> List[Dict[str, Any]]:
    return s.rows("""SELECT 'Role' kind, granted_role privilege, admin_option FROM dba_role_privs WHERE grantee=:u
        UNION ALL SELECT 'System', privilege, admin_option FROM dba_sys_privs WHERE grantee=:u
        UNION ALL SELECT 'Object', privilege || ' ON ' || owner || '.' || table_name, grantable FROM dba_tab_privs WHERE grantee=:u
        UNION ALL SELECT 'Quota', tablespace_name || ' ' || DECODE(max_bytes,-1,'UNLIMITED',ROUND(max_bytes/1048576)||' MB'), '-'
        FROM dba_ts_quotas WHERE username=:u ORDER BY 1, 2""", u=user)


SYSTEM_PRIVILEGES = ["CREATE SESSION", "CREATE TABLE", "CREATE VIEW", "CREATE SEQUENCE", "CREATE PROCEDURE", "CREATE TRIGGER",
                     "CREATE SYNONYM", "CREATE TYPE", "CREATE MATERIALIZED VIEW", "CREATE JOB", "CREATE DATABASE LINK",
                     "UNLIMITED TABLESPACE", "SELECT ANY TABLE", "DEBUG CONNECT SESSION"]


def privilege(text: str) -> str:
    p = " ".join((text or "").upper().split())
    if not re.fullmatch(r"[A-Z][A-Z0-9_$# ]{1,80}", p):
        raise ValueError(f"'{text}' is not a valid role or privilege.")
    return p


def quota(text: str) -> str:
    q = (text or "").strip().upper()
    if not re.fullmatch(r"UNLIMITED|0|\d+[KMGT]", q):
        raise ValueError("Quota must be UNLIMITED or a size such as 500M or 10G.")
    return q


def sql_create_user(name, password, tablespace, temp, quota_text, privileges: Sequence[str]) -> List[str]:
    u = ident(name, "username")
    out = [f'CREATE USER {u} IDENTIFIED BY "{oracle_password(password)}" DEFAULT TABLESPACE {ident(tablespace, "tablespace name")} '
           f'TEMPORARY TABLESPACE {ident(temp, "tablespace name")} QUOTA {quota(quota_text)} ON {ident(tablespace)}']
    return out + [f"GRANT {privilege(p)} TO {u}" for p in privileges]


def sql_alter_user(name, *, password=None, lock=None, tablespace=None, temp=None, quota_text=None) -> List[str]:
    u, out = quoted(name), []
    if password:
        out.append(f'ALTER USER {u} IDENTIFIED BY "{oracle_password(password)}"')
    if lock is not None:
        out.append(f"ALTER USER {u} ACCOUNT {'LOCK' if lock else 'UNLOCK'}")
    if tablespace:
        out.append(f"ALTER USER {u} DEFAULT TABLESPACE {ident(tablespace, 'tablespace name')}")
        if quota_text:
            out.append(f"ALTER USER {u} QUOTA {quota(quota_text)} ON {ident(tablespace)}")
    if temp:
        out.append(f"ALTER USER {u} TEMPORARY TABLESPACE {ident(temp, 'tablespace name')}")
    return out


def execute_all(profile: Dict[str, Any], statements: Sequence[str]) -> None:
    """Run DDL statements in order. Stops at the first error and says which ones already ran."""
    guard_change(profile)
    done = 0
    with session(profile, 300) as s:
        for sql in statements:
            try:
                s.run(sql)
                done += 1
                logger.info(f"SQL executed: {sql}")
            except oracledb.Error as e:
                note = f"\n{done} earlier statement(s) already took effect." if done else ""
                raise OracleError(clean_error(e) + note)


# ---- tablespaces -------------------------------------------------------

def tablespaces(s: Session) -> List[Dict[str, Any]]:
    rows = s.rows("""SELECT t.tablespace_name AS name, t.contents, t.status, NVL(d.bytes,0) AS allocated,
        NVL(d.maxb,0) AS max_size, NVL(d.files,0) AS files, NVL(d.auto,0) AS auto,
        CASE WHEN t.contents='TEMPORARY' THEN NVL(u.used,0) ELSE NVL(d.bytes,0)-NVL(f.free,0) END AS used
        FROM dba_tablespaces t
        LEFT JOIN (SELECT tablespace_name, SUM(bytes) bytes, SUM(GREATEST(bytes, DECODE(autoextensible,'YES',maxbytes,0))) maxb,
                   COUNT(*) files, SUM(DECODE(autoextensible,'YES',1,0)) auto FROM
                   (SELECT tablespace_name,bytes,maxbytes,autoextensible FROM dba_data_files
                    UNION ALL SELECT tablespace_name,bytes,maxbytes,autoextensible FROM dba_temp_files)
                   GROUP BY tablespace_name) d ON d.tablespace_name=t.tablespace_name
        LEFT JOIN (SELECT tablespace_name, SUM(bytes) free FROM dba_free_space GROUP BY tablespace_name) f
               ON f.tablespace_name=t.tablespace_name
        LEFT JOIN (SELECT tablespace_name, SUM(allocated_space-free_space) used FROM dba_temp_free_space GROUP BY tablespace_name) u
               ON u.tablespace_name=t.tablespace_name
        ORDER BY t.tablespace_name""")
    for r in rows:
        r["used"] = max(0, r["used"])   # inside a PDB the temporary view can report more free than allocated
        r["free"] = r["allocated"] - r["used"]
        r["percent"] = 100.0 * r["used"] / r["max_size"] if r["max_size"] else 0.0
        r["autoextend"] = "Yes" if r["auto"] else "No"
    return rows


def datafiles(s: Session, tablespace: str) -> List[Dict[str, Any]]:
    return s.rows("""SELECT file_id, file_name, bytes, maxbytes, autoextensible, increment_by, status FROM dba_data_files
        WHERE tablespace_name=:t UNION ALL SELECT file_id, file_name, bytes, maxbytes, autoextensible, increment_by, status
        FROM dba_temp_files WHERE tablespace_name=:t ORDER BY 1""", t=tablespace)


def tablespace_owners(s: Session, tablespace: str) -> List[Dict[str, Any]]:
    return s.rows("SELECT owner, SUM(bytes) bytes, COUNT(*) segments FROM dba_segments WHERE tablespace_name=:t "
                  "GROUP BY owner ORDER BY 2 DESC", t=tablespace)


def _size(text: str) -> str:
    v = (text or "").strip().upper()
    if not re.fullmatch(r"\d+[KMGT]", v):
        raise ValueError(f"'{text}' is not a size. Use for example 500M or 10G.")
    return v


def _datafile(path: str) -> str:
    if not re.fullmatch(r"[A-Za-z]?:?[/\\+][^'\"\r\n;]+", path or ""):
        raise ValueError("Enter the full path of the datafile on the database server.")
    return literal(path)


def _auto(next_size: str, max_size: str) -> str:
    top = "UNLIMITED" if max_size.strip().upper() == "UNLIMITED" else _size(max_size)
    return f"AUTOEXTEND ON NEXT {_size(next_size)} MAXSIZE {top}"


def sql_create_tablespace(name, path, size, next_size="100M", max_size="UNLIMITED") -> str:
    return f"CREATE TABLESPACE {ident(name, 'tablespace name')} DATAFILE {_datafile(path)} SIZE {_size(size)} {_auto(next_size, max_size)}"


def sql_add_datafile(name, path, size, next_size="100M", max_size="UNLIMITED", temp=False) -> str:
    return (f"ALTER TABLESPACE {ident(name)} ADD {'TEMPFILE' if temp else 'DATAFILE'} {_datafile(path)} "
            f"SIZE {_size(size)} {_auto(next_size, max_size)}")


def sql_resize_datafile(path, size, temp=False) -> str:
    return f"ALTER DATABASE {'TEMPFILE' if temp else 'DATAFILE'} {_datafile(path)} RESIZE {_size(size)}"


def sql_autoextend(path, on: bool, next_size="100M", max_size="UNLIMITED", temp=False) -> str:
    return (f"ALTER DATABASE {'TEMPFILE' if temp else 'DATAFILE'} {_datafile(path)} "
            + (_auto(next_size, max_size) if on else "AUTOEXTEND OFF"))


# ---- monitoring (base views only: no Diagnostic or Tuning Pack) ---------

def sessions(s: Session) -> Optional[List[Dict[str, Any]]]:
    return s.optional("""SELECT sid, serial# AS serial, username, status, osuser, machine, program, event,
        blocking_session, last_call_et AS idle_seconds, sql_id FROM v$session WHERE type='USER' ORDER BY status, sid""")


def health(s: Session) -> Dict[str, Any]:
    info = database_info(s)
    out: Dict[str, Any] = {"info": info, "checks": []}
    add = lambda title, status, detail: out["checks"].append((title, status, detail))
    add("Instance", "ok" if info.get("status", "OPEN") == "OPEN" else "fail", info.get("status") or "Connected")
    add("Open mode", "ok" if info["open_mode"].startswith("READ WRITE") else "warning", info["open_mode"] or "Not visible to this user")
    sess = sessions(s)
    if sess is None:
        add("Sessions", "warning", "This user may not read V$SESSION.")
    else:
        blocked = [r for r in sess if r["blocking_session"]]
        add("Active sessions", "ok", f"{sum(r['status'] == 'ACTIVE' for r in sess)} active of {len(sess)}")
        add("Blocking sessions", "fail" if blocked else "ok", f"{len(blocked)} session(s) are waiting for a lock" if blocked else "None")
    try:
        full = [t for t in tablespaces(s) if t["percent"] >= 85 and t["contents"] != "TEMPORARY"]
        add("Tablespaces", "warning" if full else "ok",
            ", ".join(f"{t['name']} {t['percent']:.0f}% of its maximum" for t in full) or "All below 85% of their maximum size")
    except oracledb.DatabaseError:
        add("Tablespaces", "warning", "This user may not read DBA views.")
    bad = s.value("SELECT COUNT(*) FROM all_objects WHERE status='INVALID'")
    add("Invalid objects", "warning" if bad else "ok", f"{bad} invalid" if bad else "None")
    pdbs = s.optional("SELECT name, open_mode FROM v$pdbs ORDER BY con_id") or []
    add("Pluggable databases", "ok", ", ".join(f"{p['name']} ({p['open_mode']})" for p in pdbs) or "None")
    arc = archive(s)
    add("Archive log mode", "ok", arc["mode"] or "Not visible to this user")
    if arc["fra_percent"] is not None:
        add("Fast Recovery Area", "fail" if arc["fra_percent"] > 90 else "ok", f"{arc['fra_percent']:.0f}% used of {arc['fra_dest']}")
    add("Character set", "ok" if info["charset"] in ("AL32UTF8", "UTF8") else "warning", info["charset"])
    return out


def archive(s: Session) -> Dict[str, Any]:
    out: Dict[str, Any] = {"mode": "", "dests": [], "fra_percent": None, "fra_dest": "", "usage": []}
    for r in s.optional("SELECT log_mode FROM v$database") or []:
        out["mode"] = r["log_mode"]
    out["dests"] = s.optional("SELECT dest_name, status, destination, error FROM v$archive_dest WHERE status <> 'INACTIVE'") or []
    for r in s.optional("SELECT name, space_limit, space_used, space_reclaimable FROM v$recovery_file_dest") or []:
        if r["name"] and r["space_limit"]:
            out.update(fra_dest=r["name"], fra_percent=100.0 * (r["space_used"] - r["space_reclaimable"]) / r["space_limit"])
    out["usage"] = s.optional("SELECT file_type, percent_space_used, percent_space_reclaimable, number_of_files "
                              "FROM v$recovery_area_usage") or []
    return out


def performance(s: Session) -> List[Dict[str, Any]]:
    names = ("user commits", "user rollbacks", "user calls", "parse count (hard)", "physical reads", "session logical reads",
             "redo size", "DB time", "CPU used by this session", "sorts (disk)")
    rows = s.optional("SELECT name, value FROM v$sysstat WHERE name IN (" + ",".join(literal(n) for n in names) + ") ORDER BY name")
    mem = s.optional("SELECT 'SGA' AS name, SUM(value) AS value FROM v$sga UNION ALL "
                     "SELECT 'PGA allocated', value FROM v$pgastat WHERE name='total PGA allocated'")
    return (rows or []) + (mem or [])


# ---- SQL workspace -----------------------------------------------------

def split_statements(text: str) -> List[Tuple[int, int, str]]:
    """
    Split a script into (start, end, sql). Follows SQL*Plus: ';' ends SQL, and a line with only '/'
    ends PL/SQL. Quotes, q-quotes and comments are respected.
    """
    out: List[Tuple[int, int, str]] = []
    n, i, start = len(text), 0, 0

    def is_plsql(chunk: str) -> bool:
        body = re.sub(r"--[^\n]*|/\*.*?\*/", " ", chunk, flags=re.S).strip()
        return bool(re.match(r"(BEGIN|DECLARE)\b|WITH\s+(FUNCTION|PROCEDURE)\b|CREATE\s+(OR\s+REPLACE\s+)?((NON)?EDITIONABLE\s+)?"
                             r"(FUNCTION|PROCEDURE|PACKAGE|TRIGGER|TYPE\s+BODY)\b", body, re.I))

    def emit(end: int, plsql: bool):
        raw = text[start:end]
        sql = raw.strip()
        if not plsql:
            sql = sql.rstrip(";").rstrip()
        if re.sub(r"--[^\n]*|/\*.*?\*/", "", sql, flags=re.S).strip():
            lead = len(raw) - len(raw.lstrip())
            out.append((start + lead, end, sql))

    while i < n:
        two = text[i:i + 2]
        if two == "--":
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif two == "/*":
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif two.lower() == "q'" and i + 2 < n and not (i and (text[i - 1].isalnum() or text[i - 1] == "_")):
            close = {"[": "]", "(": ")", "{": "}", "<": ">"}.get(text[i + 2], text[i + 2]) + "'"
            j = text.find(close, i + 3)
            i = n if j < 0 else j + 2
        elif text[i] in "'\"":
            j = text.find(text[i], i + 1)
            i = n if j < 0 else j + 1
        elif text[i] == "/" and re.match(r"/[ \t]*(\r?\n|$)", text[i:]) and not text[text.rfind("\n", 0, i) + 1:i].strip():
            emit(i, is_plsql(text[start:i]))
            j = text.find("\n", i)
            i = start = n if j < 0 else j + 1
        elif text[i] == ";" and not is_plsql(text[start:i]):
            emit(i + 1, False)
            i += 1
            start = i
        else:
            i += 1
    emit(n, is_plsql(text[start:]))
    return out


_SKIP = re.compile(r"--[^\n]*|/\*.*?(?:\*/|$)", re.S)
_LITERAL = re.compile(r"""--[^\n]*|/\*.*?(?:\*/|$)|(?<![A-Za-z0-9_$#])n?q'(?:\[.*?\]|\(.*?\)|\{.*?\}|<.*?>|(.).*?\1)'|n?'(?:[^']|'')*'|"[^"]*\"""", re.S | re.I)


def bare(sql: str) -> str:
    """The statement in capitals, without comments and without the text inside quotes."""
    return " ".join(_LITERAL.sub(lambda m: " " if m.group(0)[:2] in ("--", "/*") else "''", sql).upper().split())


def classify(sql: str) -> str:
    """
    query | dml | ddl | plsql | transaction | other. This only reads keywords: it decides which questions to ask.
    It is not a security boundary. A SELECT can call a function that changes data; only a database account without
    write privileges is really read-only.
    """
    body = bare(sql).lstrip("( ")
    word = (re.match(r"[A-Z]+", body) or [""])[0]
    if word in ("SELECT", "WITH"):
        return "query"
    if word in ("INSERT", "UPDATE", "DELETE", "MERGE", "LOCK"):
        return "dml"
    if word in ("BEGIN", "DECLARE", "CALL"):
        return "plsql"
    if word in ("COMMIT", "ROLLBACK", "SAVEPOINT", "SET"):
        return "transaction"
    if word in ("CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT", "REVOKE", "RENAME", "COMMENT", "ANALYZE", "PURGE", "FLASHBACK", "AUDIT",
                "NOAUDIT", "ASSOCIATE", "DISASSOCIATE", "ADMINISTER"):
        return "ddl"
    return "other"


def read_only_problem(sql: str) -> str:
    """Why this statement may not run on a read-only connection, or ''."""
    body = bare(sql)
    if re.match(r"(COMMIT|ROLLBACK)\b", body):
        return ""
    if classify(sql) != "query":
        return "Only SELECT statements are allowed."
    if re.match(r"\(*\s*WITH (FUNCTION|PROCEDURE)\b", body):
        return "A query that defines its own PL/SQL function can change data, so it is not allowed."
    if re.search(r"\bFOR UPDATE\b", body):
        return "SELECT ... FOR UPDATE locks rows, so it is not allowed."
    return ""


def _top_level(body: str) -> str:
    """Without everything in brackets: the WHERE of a subquery does not protect the outer statement."""
    out, depth = [], 0
    for ch in body:
        depth += ch == "("
        if not depth:
            out.append(ch)
        depth -= ch == ")" and depth > 0
    return "".join(out)


def danger(sql: str) -> str:
    """Why this statement deserves a confirmation, or ''."""
    body = bare(sql)
    if re.match(r"(DROP|TRUNCATE|PURGE)\b", body):
        return "It permanently removes data or objects."
    if re.match(r"(DELETE|UPDATE)\b", body) and not re.search(r"\bWHERE\b", _top_level(body)):
        return "It has no WHERE clause, so it changes every row."
    if re.match(r"ALTER (SYSTEM|DATABASE|PLUGGABLE)\b", body):
        return "It changes the whole database."
    if re.match(r"(BEGIN|DECLARE|CALL)\b", body):
        if re.search(r"\bEXECUTE IMMEDIATE\b|\bDBMS_SQL\b|\bDBMS_UTILITY\.EXEC_DDL", body):
            return "It runs dynamic SQL that can change anything."
        if re.search(r"\bCOMMIT\b", body):
            return "It contains COMMIT, so your open changes are saved and cannot be rolled back."
    return ""


_PASSWORD_SQL = re.compile(r"""(\bIDENTIFIED\s+BY\s+(?:VALUES\s+)?|\bREPLACE\s+(?=\S+\s*;?\s*$)|\b(?:PASSWORD|PASSWD|PWD)\s*(?::?=|=>)\s*)("[^"]*"|'(?:[^']|'')*'|[^\s;,)]+)""", re.I)


def safe_sql(sql: str) -> str:
    """For history and logs: known passwords and everything after IDENTIFIED BY is hidden."""
    return _PASSWORD_SQL.sub(lambda m: m.group(1) + "********", logger.scrub(sql))


class Workspace:
    """One open session for one SQL tab. autocommit is always off."""

    def __init__(self, profile: Dict[str, Any], read_only: bool):
        self.con, self.read_only = connect(profile), read_only
        self._busy = threading.RLock()     # one call at a time: a session is never closed under a running statement
        self.running = False

    def execute(self, sql: str, max_rows: int = 1000) -> Dict[str, Any]:
        with self._busy:
            self.running = True
            try:
                return self._execute(sql, max_rows)
            finally:
                self.running = False

    def _execute(self, sql: str, max_rows: int) -> Dict[str, Any]:
        kind = classify(sql)
        if self.read_only and (why := read_only_problem(sql)):
            raise OracleError(f"This connection is in read-only mode. {why}")
        t = datetime.datetime.now()
        cur = self.con.cursor()
        try:
            if self.read_only and kind == "query":
                # The database itself refuses changes, even from a function called by the query
                self.con.rollback()
                cur.execute("SET TRANSACTION READ ONLY")
            cur.arraysize = min(max_rows, 500)
            out_text: List[str] = []
            if kind == "plsql":
                cur.callproc("dbms_output.enable", [100000])
            cur.execute(sql)
            result: Dict[str, Any] = {"kind": kind, "columns": [], "rows": [], "more": False, "count": cur.rowcount, "output": ""}
            if cur.description:
                result["columns"] = [d[0] for d in cur.description]
                rows = cur.fetchmany(max_rows + 1)
                result.update(more=len(rows) > max_rows, rows=[tuple(show(v) for v in r) for r in rows[:max_rows]])
                result["count"] = len(result["rows"])
            if kind == "plsql":
                line, status = cur.var(str), cur.var(int)
                while True:
                    cur.callproc("dbms_output.get_line", (line, status))
                    if status.getvalue() != 0:
                        break
                    out_text.append(line.getvalue() or "")
                result["output"] = "\n".join(out_text)
            result["warning"] = str(cur.warning) if cur.warning else ""
            result["seconds"] = (datetime.datetime.now() - t).total_seconds()
            return result
        except oracledb.Error as e:
            raise OracleError(clean_error(e))
        finally:
            cur.close()

    @property
    def in_transaction(self) -> bool:
        try:
            return bool(self.con.transaction_in_progress)
        except (oracledb.Error, AttributeError):
            return False

    def commit(self):
        with self._busy:
            self._safe(self.con.commit)

    def rollback(self):
        with self._busy:
            self._safe(self.con.rollback)

    def cancel(self):
        """Ask the database to stop the running statement. Does nothing when no statement runs."""
        if self.running:
            self._safe(self.con.cancel)

    def close(self):
        """Stops a running statement first. Uncommitted changes are rolled back, never committed silently."""
        try:
            self.cancel()
        except OracleError:
            pass
        with self._busy:
            try:
                self.con.rollback()
                self.con.close()
            except oracledb.Error:
                pass

    @staticmethod
    def _safe(fn: Callable[[], None]):
        try:
            fn()
        except oracledb.Error as e:
            raise OracleError(clean_error(e))


def encrypted(s: "Session", profile: Dict[str, Any]) -> bool:
    """Whether this session's network traffic is encrypted. False when it cannot be proven."""
    if is_tls(profile) or str(s.value("SELECT SYS_CONTEXT('USERENV','NETWORK_PROTOCOL') FROM dual") or "").lower() == "tcps":
        return True
    try:    # native encryption, only with an Oracle Client; ordinary users may not read this view
        rows = s.rows("SELECT network_service_banner AS b FROM v$session_connect_info WHERE sid = SYS_CONTEXT('USERENV','SID')")
        return any(re.search(r"(AES|3DES|RC4|ARIA|SEED|GOST)\S* encryption service adapter", r["b"] or "", re.I) for r in rows)
    except oracledb.Error:
        return False


def is_this_computer(profile: Dict[str, Any]) -> bool:
    return (profile.get("host") or "localhost").strip().lower() in ("localhost", "127.0.0.1", "::1")


def identity(profile: Dict[str, Any]) -> Tuple:
    """What decides which database and which account a session belongs to."""
    return tuple(str(profile.get(k) or "") for k in ("host", "port", "protocol", "wallet", "service", "connect_by", "username", "role"))
