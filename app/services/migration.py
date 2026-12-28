"""Copy schemas from one database to another with Data Pump, then compare both sides."""

import re

from pathlib import Path
from typing import Any, Dict, List, Tuple

from app.core.jobs import Job, JobFailed
from app.security.validate import ident
from app.services import dumpfiles
from app.services import oracle_service as ora
from app.utils import format_bytes

# Data Pump does not move these as schema objects of the same count
_IGNORED = ("LOB", "INDEX PARTITION", "TABLE PARTITION", "INDEX SUBPARTITION", "TABLE SUBPARTITION", "LOB PARTITION", "JOB")


def major(version: str) -> Tuple[int, int]:
    parts = [int(p) for p in re.findall(r"\d+", version)[:2]] + [0, 0]
    return parts[0], parts[1]


def precheck(source: Dict[str, Any], target: Dict[str, Any], schemas: List[str], mapping: Dict[str, str]) -> Dict[str, Any]:
    """Read-only comparison of the two databases. checks: [(title, status, detail)]"""
    checks: List[Tuple[str, str, str]] = []
    names = [ident(s, "schema name") for s in schemas]
    if not names:
        raise ValueError("Choose at least one schema.")
    with ora.session(source, 120) as s:
        si = ora.database_info(s)
        have = {r["username"] for r in ora.schemas(s, True)}
        size = sum((s.value("SELECT NVL(SUM(bytes),0) FROM dba_segments WHERE owner=:o", o=n) or 0) for n in names)
        used_ts = {r["tablespace_name"] for n in names for r in
                   s.rows("SELECT DISTINCT tablespace_name FROM dba_segments WHERE owner=:o", o=n)}
        source_id = s.value("SELECT SYS_CONTEXT('USERENV','DB_UNIQUE_NAME')||'/'||SYS_CONTEXT('USERENV','CON_NAME')||'/'||SYS_CONTEXT('USERENV','SERVER_HOST') FROM dual")
    missing = [n for n in names if n not in have]
    checks.append(("Source schemas", "fail" if missing else "ok",
                   f"Not found: {', '.join(missing)}" if missing else f"{', '.join(names)} · {format_bytes(size)}"))
    with ora.session(target, 120) as t:
        ti = ora.database_info(t)
        existing = {r["username"] for r in ora.schemas(t, True)}
        target_ts = {r["name"]: r for r in ora.tablespaces(t)}
        busy = []
        for n in names:
            m = mapping.get(n, n)
            if m in existing:
                c = t.value("SELECT COUNT(*) FROM all_objects WHERE owner=:o", o=m)
                if c:
                    busy.append(f"{m} ({c} objects)")
        target_id = t.value("SELECT SYS_CONTEXT('USERENV','DB_UNIQUE_NAME')||'/'||SYS_CONTEXT('USERENV','CON_NAME')||'/'||SYS_CONTEXT('USERENV','SERVER_HOST') FROM dual")
    if source_id == target_id and any(mapping.get(n, n) == n for n in names):
        checks.append(("Target", "fail", "Source and target are the same database. Give every schema a new name."))
    sv, tv = major(si["version"]), major(ti["version"])
    version = ""
    if tv < sv:
        version = f"{tv[0]}.{tv[1]}"
        checks.append(("Version", "warning", f"Oracle {si['version']} → {ti['version']} (older). The export uses VERSION={version}. "
                       "Objects that use newer features are left out or fail: compare the report carefully."))
    else:
        checks.append(("Version", "ok", f"Oracle {si['version']} → {ti['version']}"))
    if si["charset"] == ti["charset"]:
        checks.append(("Character set", "ok", si["charset"]))
    elif ti["charset"] == "AL32UTF8":
        checks.append(("Character set", "warning", f"{si['charset']} → AL32UTF8. Text needs more bytes: watch for ORA-12899."))
    else:
        checks.append(("Character set", "fail" if si["charset"] in ("AL32UTF8", "UTF8") else "warning",
                       f"{si['charset']} → {ti['charset']}. Khmer and other Unicode text would be lost."))
    checks.append(("Existing target schemas", "warning" if busy else "ok",
                   f"{', '.join(busy)} already have objects. Existing tables are skipped, so counts may differ." if busy else "None"))
    absent = sorted(used_ts - set(target_ts))
    checks.append(("Tablespaces", "warning" if absent else "ok",
                   f"Missing in the target: {', '.join(absent)}. They will be mapped to USERS." if absent else ", ".join(sorted(used_ts)) or "None"))
    room = sum(max(0, x["max_size"] - x["used"]) for x in target_ts.values() if x["contents"] == "PERMANENT")
    checks.append(("Target space", "ok" if room > size * 1.2 else "fail", f"{format_bytes(room)} available, {format_bytes(size)} needed"))
    return {"checks": checks, "version": version, "size": size, "missing_tablespaces": absent, "source": si, "target": ti}


def snapshot(profile: Dict[str, Any], schema: str, count_rows: bool = True) -> Dict[str, Any]:
    with ora.session(profile, 1800) as s:
        objs = {k: v for k, v in ora.object_counts(s, schema).items() if k not in _IGNORED}
        invalid = [f"{r['object_type']} {r['object_name']}" for r in s.rows(
            "SELECT object_type, object_name FROM all_objects WHERE owner=:o AND status='INVALID'", o=schema)]
        tables = {}
        if count_rows:
            for r in s.rows("""SELECT table_name FROM all_tables WHERE owner=:o AND nested='NO' AND secondary='N' AND
                            (iot_type IS NULL OR iot_type='IOT') AND temporary='N'""", 20000, o=schema):
                tables[r["table_name"]] = s.value(f"SELECT COUNT(*) FROM {ora.quoted(schema)}.{ora.quoted(r['table_name'])}")
    return {"objects": objs, "invalid": invalid, "tables": tables}


def compare(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    """Differences that mean the migration is not complete. Empty = everything matches."""
    out = []
    for kind, n in sorted(before["objects"].items()):
        got = after["objects"].get(kind, 0)
        if got < n:
            out.append(f"{kind}: {n} in the source, {got} in the target")
    for table, n in sorted(before["tables"].items()):
        got = after["tables"].get(table)
        if got is None:
            out.append(f"Table {table} is missing in the target")
        elif got != n:
            out.append(f"Table {table}: {n} rows in the source, {got} in the target")
    new = sorted(set(after["invalid"]) - set(before["invalid"]))
    if new:
        out.append(f"{len(new)} newly invalid object(s): {', '.join(new[:10])}{' …' if len(new) > 10 else ''}")
    return out


def migrate(job: Job, ctx, source_name: str, target_name: str, schemas: List[str], mapping: Dict[str, str],
            new_password: str = "") -> Dict[str, Any]:
    source, target = ctx.profile(source_name), ctx.profile(target_name)
    names = [ident(s, "schema name") for s in schemas]
    mapping = {ident(k): ident(v, "schema name") for k, v in mapping.items() if v}
    for prof, label in ((source, "source"), (target, "target")):
        if not prof.get("container"):
            raise JobFailed(f"The {label} is a remote database without a container on this computer. "
                            "Its dump folder cannot be reached from here.")
    try:
        ora.guard_change(target, "The migration")
    except ora.OracleError as e:
        raise JobFailed(str(e))
    job.status("Checking compatibility", state="Validating")
    pre = precheck(source, target, names, mapping)
    for title, status, detail in pre["checks"]:
        job.log(f"[{status}] {title}: {detail}")
        if status == "warning":
            job.warnings = True
    if any(c[1] == "fail" for c in pre["checks"]):
        raise JobFailed("The compatibility check failed. Nothing was exported.")
    job.status("Counting source objects and rows")
    before = {n: snapshot(source, n) for n in names}
    job.check_cancel()

    job.status("Exporting from the source")
    ok, msg, dump = ctx.backup(source).execute_backup(
        source, job.log, lambda t, p: job.status(f"Export: {t}"), job.stop_event, "SCHEMA", ",".join(names), "MIGRATE",
        compress=False, extra={"consistent": True, "version": pre["version"]}, profile_name=source_name)
    job.check_cancel()
    if not ok:
        raise JobFailed(f"Export failed. Nothing was imported.\n{msg}")
    try:
        docker = ctx.docker
        t_ok, resolved, t_msg = docker.resolve_profile_paths(target)
        if not t_ok:
            raise JobFailed(t_msg)
        copied = None
        if Path(resolved["windows_dump_path"]).resolve() != Path(dump).parent.resolve():
            job.status("Copying the dump file to the target folder")
            copied = dumpfiles.copy(str(dump), resolved["windows_dump_path"],
                                    lambda p: job.status("Copying the dump file to the target folder", p), job.stop_event)
        job.status("Importing into the target")
        opts = {"mode": "SCHEMA", "schemas": ",".join(names), "table_exists_action": "SKIP", "dump_schemas": names,
                "remap_schema": ",".join(f"{a}:{b}" for a, b in mapping.items() if a in names and a != b),
                "remap_tablespace": ",".join(f"{x}:USERS" for x in pre["missing_tablespaces"]),
                "new_user_password": new_password}
        ok, msg = ctx.restore(target).execute_restore(
            target, Path(dump).name, opts, job.log, lambda t, p: job.status(f"Import: {t}"), job.stop_event, target_name)
        if copied:
            copied.unlink(missing_ok=True)
        job.check_cancel()
        if not ok:
            raise JobFailed(msg)
        job.log(msg)
    finally:
        job.log(f"The export is kept as a backup: {dump}")

    job.status("Comparing source and target")
    report, problems = [], 0
    for n in names:
        t = mapping.get(n, n)
        after = snapshot(target, t)
        diff = compare(before[n], after)
        problems += len(diff)
        report.append({"schema": n, "target": t, "tables": len(before[n]["tables"]),
                       "rows": sum(before[n]["tables"].values()), "objects": sum(before[n]["objects"].values()), "differences": diff})
        job.log(f"{n} → {t}: {len(before[n]['tables'])} tables, {sum(before[n]['tables'].values())} rows; "
                + ("everything matches" if not diff else f"{len(diff)} difference(s)"))
        for d in diff:
            job.warn(d)
        if t != n and any("invalid object" in d for d in diff):
            job.warn(f"Views and code that name the old schema inside their text ({n}.TABLE) do not work in {t}. Oracle does not change that text: correct it there and compile again.")
    job.status("Migration verified" if not problems else f"Finished with {problems} difference(s)", 100)
    return {"report": report, "checks": pre["checks"], "dump": str(dump)}


def report_markdown(source: str, target: str, result: Dict[str, Any]) -> str:
    lines = ["# Schema migration report", "", f"Source: {source}  ", f"Target: {target}  ", f"Dump: {result['dump']}", "", "## Checks", ""]
    lines += [f"- {s.upper()} — {t}: {d}" for t, s, d in result["checks"]]
    for r in result["report"]:
        lines += ["", f"## {r['schema']} → {r['target']}", "", f"{r['tables']} tables, {r['rows']} rows, {r['objects']} objects", ""]
        lines += [f"- {d}" for d in r["differences"]] or ["All table, row and object counts match."]
    return "\n".join(lines) + "\n"
