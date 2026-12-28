"""
Optional integration test against a DISPOSABLE Oracle container that it creates itself.
It is not found by 'unittest discover' and never touches containers it did not create.

    python tests/integration_live.py create   build a new database through the wizard's own code (10-30 min)
    python tests/integration_live.py attach   recreate the container around the same database, with a Windows dump folder
                                              (Docker Desktop may ask to share the folder: choose Yes)
    python tests/integration_live.py run      exercise SQL, backup, restore, migration, scheduler, monitoring
    python tests/integration_live.py remote   only the restore to another server, after 'run'
    python tests/integration_live.py clean    remove only the test container, its volume and its files
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
WORK = Path(os.environ.get("TUFU_IT_DIR") or ROOT / ".integration")
os.environ["TUFU_DATA_DIR"] = str(WORK / "data")
os.environ["TUFU_MEMORY_CREDENTIALS"] = "1"
sys.stdout.reconfigure(encoding="utf-8")

NAME, VOLUME = "tufu-it-oracle", "tufu-it-oracle-data"
IMAGE = os.environ.get("TUFU_IT_IMAGE", "hunsreng/oracle12c:tufu")
STATE = WORK / "state.json"          # holds the throwaway password of the test database only


def context():
    from app.core.context import AppContext
    return AppContext(legacy_config=WORK / "none.json")


def wait(job, echo=False):
    last = ""
    while job.active:
        if echo and job.operation != last:
            last = job.operation
            print(time.strftime("%H:%M:%S"), job.state, "|", last, flush=True)
        time.sleep(0.5)
    print(time.strftime("%H:%M:%S"), "=>", job.state, job.error, flush=True)
    return job


def create():
    from app.security.validate import generate_password
    from app.services.container_spec import GB, ContainerSpec, probe_image, reserved_ports, suggest_port
    from app.services.provision import provision
    WORK.mkdir(parents=True, exist_ok=True)
    ctx = context()
    assert NAME not in [c["name"] for c in ctx.docker.containers()], "Test container already exists: run 'clean' first."
    facts = probe_image(ctx.docker, IMAGE)
    spec = ContainerSpec(image=IMAGE, name=NAME, profile=facts.profile, version=facts.version, password=generate_password(),
                         host_port=suggest_port(1533, reserved_ports(ctx.docker.containers())), volume=VOLUME,
                         memory=int(2.5 * GB), cpus=2, restart="no")
    saved = {}
    job = wait(ctx.jobs.submit("create", "container", lambda j: provision(
        j, ctx.docker, spec, facts, lambda p: saved.update(p) or "test")), echo=True)
    (WORK / "create.log").write_text("\n".join(job.lines), encoding="utf-8")
    assert spec.password not in "\n".join(job.lines), "PASSWORD LEAKED INTO THE JOB LOG"
    assert spec.password not in json.dumps(ctx.docker.inspect("container", NAME)), "PASSWORD VISIBLE IN DOCKER INSPECT"
    if job.state in ("Completed", "Completed with warnings"):
        STATE.write_text(json.dumps(saved), encoding="utf-8")
        print("connected:", job.result["connected"], job.result.get("info"))
    return job.state


def attach():
    """Same database, new container: the wizard's 'reuse an existing database' path."""
    from app.services.container_spec import GB, ContainerSpec, probe_image
    from app.services.provision import provision
    ctx, prof = context(), json.loads(STATE.read_text(encoding="utf-8"))
    ctx.docker.container_action("stop", NAME)
    ctx.docker.remove_container(NAME)
    facts, saved = probe_image(ctx.docker, IMAGE), {}
    spec = ContainerSpec(image=IMAGE, name=NAME, profile=facts.profile, version=facts.version, password=prof["password"], host_port=prof["port"],
                         volume=VOLUME, dump_folder="" if os.environ.get("TUFU_IT_NO_FOLDER") else str(WORK / "dump តេស្ត folder"), memory=int(2.5 * GB), cpus=2, restart="no", reuse_database=True)
    job = wait(ctx.jobs.submit("attach", "container", lambda j: provision(j, ctx.docker, spec, facts, lambda p: saved.update(p) or "test")), echo=True)
    if job.state in ("Completed", "Completed with warnings"):
        STATE.write_text(json.dumps(saved), encoding="utf-8")
    return job.state


def bridge_dump_folder(ctx):
    """
    Used only while the container has no Windows folder: keeps a Windows folder and a container folder
    equal with 'docker cp', so the real backup and restore code runs against real Oracle. This does NOT test the mapping itself.
    """
    from app.docker_manager import DockerManager
    host, box = WORK / "dump តេស្ត folder", "/opt/oracle/oradata/it_dump"
    host.mkdir(exist_ok=True)
    ctx.docker.call(["exec", NAME, "mkdir", "-p", box])
    original, seen = DockerManager.run_datapump, {}

    def resolve(self, profile, strict=False):
        return True, {**profile, "windows_dump_path": str(host), "container_dump_path": box}, "bridged"

    def pump(self, container, tool, *a, **k):
        for f in host.iterdir():
            if seen.get(f.name) != f.stat().st_mtime:
                self.run_docker_command(["cp", str(f), f"{container}:{box}/{f.name}"], timeout=120)
        self.run_docker_command(["exec", "-u", "0", container, "chmod", "-R", "a+rw", box])
        out = original(self, container, tool, *a, **k)
        self.run_docker_command(["cp", f"{container}:{box}/.", str(host)], timeout=120)
        seen.update({f.name: f.stat().st_mtime for f in host.iterdir()})
        return out
    DockerManager.resolve_profile_paths, DockerManager.run_datapump = resolve, pump
    return str(host)


def remote_checks(ctx, p, folder, path, path2, check):
    from app.services import migration
    from app.services import oracle_service as ora
    # restore over the network only: the same database, but without telling the application about its container
    from app.services import remote_restore as rr
    far = {**p, "container": "", "windows_dump_path": "", "container_dump_path": ""}
    with ora.session(p) as s:
        s.run("CREATE OR REPLACE DIRECTORY IT_REMOTE AS '/opt/oracle/oradata/it_dump'")
        for u in ("IT_FAR", "IT_OWN", "IT_CANCEL"):
            if s.value("SELECT COUNT(*) FROM dba_users WHERE username=:u", u=u):
                s.run(f"DROP USER {u} CASCADE")
        check("remote: folders listed", "IT_REMOTE" in [x["name"] for x in rr.directories(s)])
    opts = {"mode": "SCHEMA", "schemas": "IT_SRC", "remap_schema_old": "IT_SRC", "remap_schema_new": "IT_FAR", "new_user_password": "Far_Pw5xx"}
    box = lambda: ctx.docker.call(["exec", NAME, "ls", "/opt/oracle/oradata/it_dump"])
    before = str(box())

    def far_restore(title, o, files=(str(path),), there=(), who=far):
        return wait(ctx.jobs.submit(title, "restore", lambda j: rr.restore(j, who, "IT_REMOTE", list(files), o, list(there))))
    job = far_restore("remote restore", opts)
    check("remote: restore of a .gz", job.state in ("Completed", "Completed with warnings"), job.error or list(job.lines)[-6:])
    same = migration.compare(migration.snapshot(p, "IT_SRC"), migration.snapshot(p, "IT_FAR"))
    check("remote: data matches", not same, same)
    check("remote: temporary files removed", str(box()) == before, box())
    job = far_restore("remote again", {**opts, "table_exists_action": "TRUNCATE"})
    check("remote: replace rows of existing tables", job.state.startswith("Completed") and not migration.compare(migration.snapshot(p, "IT_SRC"), migration.snapshot(p, "IT_FAR")), job.error)
    job = far_restore("remote missing schema", {**opts, "schemas": "NOPE", "remap_schema_old": "", "remap_schema_new": ""})
    check("remote: schema not in the dump", job.state == "Failed" and "IT_SRC" in job.error, job.error)
    bad = Path(folder) / "BROKEN.DMP"
    bad.write_bytes(b"this is not a dump" * 9999)
    job = far_restore("remote broken", opts, (str(bad),))
    check("remote: broken dump gives a reason", job.state == "Failed" and "ORA-" in job.error, job.error)
    bad.unlink()
    plain = path2.name
    job = far_restore("remote on server", {"mode": "TABLES", "tables": "IT_SRC.T", "content": "DATA_ONLY", "table_exists_action": "TRUNCATE"}, (), (plain,))
    check("remote: file already on the server is used and kept", job.state.startswith("Completed") and plain in str(box()), job.error)
    ora.execute_all(p, ora.sql_create_user("it_own", "Own_Pw6xx", "it_ts", "temp", "UNLIMITED", ["CREATE SESSION", "CREATE TABLE"]) + ["GRANT READ, WRITE ON DIRECTORY IT_REMOTE TO IT_OWN"])
    job = far_restore("remote no rights", opts, who={**far, "username": "it_own", "password": "Own_Pw6xx"})
    check("remote: user without the import role is refused", job.state == "Failed" and "own schema" in job.error, job.error)
    job = ctx.jobs.submit("remote cancel", "restore", lambda j: rr.restore(j, far, "IT_REMOTE", [str(path)], {**opts, "remap_schema_new": "IT_CANCEL"}))
    while job.active and not job.operation.startswith("3/5"):
        time.sleep(0.05)
    ctx.jobs.cancel(job.id)
    asked = time.time()
    wait(job)
    print(f"cancel took {time.time() - asked:.0f} s")
    with ora.session(p) as s:
        for _ in range(45):   # Oracle can need a minute to end the worker of a stopped job
            left = s.value("SELECT COUNT(*) FROM dba_datapump_jobs WHERE job_name LIKE 'TUFU_IMP%' AND state <> 'NOT RUNNING'")
            if not left:
                break
            time.sleep(2)
        made = s.value("SELECT COUNT(*) FROM dba_users WHERE username='IT_CANCEL'")
    check("remote: cancel stops and cleans up", job.state == "Cancelled" and not left and not made and str(box()) == before, (job.state, left, made, box()))


def remote():
    """Only the restore to another server. Needs the database and the backups that 'run' made."""
    ctx, results = context(), []
    p = {**json.loads(STATE.read_text(encoding="utf-8")), "name": "it"}
    folder = WORK / "dump តេស្ត folder"
    newest = lambda pattern: max(folder.glob(pattern), key=lambda f: f.stat().st_mtime)

    def check(title, ok, detail=""):
        results.append(bool(ok))
        print("PASS" if ok else "FAIL", title, "|", str(detail)[:300].replace("\n", " / "), flush=True)
    remote_checks(ctx, p, folder, newest("ITBK_*.gz"), newest("ITPAR_*_01.DMP"), check)
    print(f"{sum(results)}/{len(results)} passed")
    return all(results)


def run():
    from app.services import diagnostics, dumpfiles, migration, scheduler
    from app.services import oracle_service as ora
    ctx, prof = context(), json.loads(STATE.read_text(encoding="utf-8"))
    for name in ("it", "it2"):
        ctx.config.save_profile(name, dict(prof))
    results = []

    def check(title, ok, detail=""):
        results.append(bool(ok))
        print("PASS" if ok else "FAIL", title, "|", str(detail)[:300].replace("\n", " / "), flush=True)

    p = ctx.profile("it")
    folder = prof["windows_dump_path"]
    if not folder:
        print("NOTE: no Windows folder is mapped; files are bridged with 'docker cp'.")
        folder = bridge_dump_folder(ctx)
    # users, tablespaces, SQL
    with ora.session(p) as s:
        for u in ("IT_SRC", "IT_COPY", "IT_MIG"):
            if s.value("SELECT COUNT(*) FROM dba_users WHERE username=:u", u=u):
                s.run(f"DROP USER {u} CASCADE")
        if s.value("SELECT COUNT(*) FROM dba_tablespaces WHERE tablespace_name='IT_TS'"):
            s.run("DROP TABLESPACE IT_TS INCLUDING CONTENTS AND DATAFILES")
    ora.execute_all(p, [ora.sql_create_tablespace("it_ts", "/opt/oracle/oradata/it_ts01.dbf", "20M", "10M", "200M")])
    ora.execute_all(p, ora.sql_create_user("it_src", "Strong_Pw1x", "it_ts", "temp", "UNLIMITED",
                                           ["CREATE SESSION", "CREATE TABLE", "CREATE VIEW", "CREATE PROCEDURE"]))
    ora.execute_all(p, ora.sql_alter_user("IT_SRC", lock=True) + ora.sql_alter_user("IT_SRC", lock=False, password="Other-Pw2 y"))
    ora.execute_all(p, [ora.sql_resize_datafile("/opt/oracle/oradata/it_ts01.dbf", "30M"),
                        ora.sql_autoextend("/opt/oracle/oradata/it_ts01.dbf", True, "10M", "300M"),
                        ora.sql_add_datafile("IT_TS", "/opt/oracle/oradata/it_ts02.dbf", "10M", "10M", "100M")])
    w = ora.Workspace({**p, "username": "it_src", "password": "Other-Pw2 y"}, read_only=False)
    script = f"""CREATE TABLE t(id NUMBER PRIMARY KEY, name VARCHAR2(200 CHAR));
        INSERT INTO t SELECT level, '{ora.KHMER_SAMPLE}' FROM dual CONNECT BY level <= 1500;
        CREATE OR REPLACE FUNCTION f RETURN NUMBER IS BEGIN RETURN 1; END;
/
        CREATE VIEW v AS SELECT * FROM t;
        BEGIN dbms_output.put_line('hello'); END;
/"""
    outs = [w.execute(x[2]) for x in ora.split_statements(script)]
    check("SQL script", len(outs) == 5 and outs[-1]["output"] == "hello", outs[-1])
    w.execute("DELETE FROM t")
    check("open transaction detected", w.in_transaction)
    w.rollback()
    r = w.execute("SELECT * FROM t ORDER BY id", 1000)
    check("rollback, paging and Khmer", r["more"] and r["count"] == 1000 and r["rows"][0][1] == ora.KHMER_SAMPLE)
    w.close()
    ro = ora.Workspace({**p, "username": "it_src", "password": "Other-Pw2 y"}, read_only=True)
    try:
        ro.execute("DELETE FROM t")
        check("read-only mode", False)
    except ora.OracleError as e:
        check("read-only mode", "read-only" in str(e))
    ro.close()
    # explorer, monitoring, characters
    with ora.session(p) as s:
        cols, rows = ora.table_page(s, "IT_SRC", "T", 2, 200)
        check("table paging", len(rows) == 200 and cols == ["ID", "NAME"])
        check("DDL", "CREATE TABLE" in ora.ddl(s, "IT_SRC", "TABLE", "T"))
        check("objects", [o["object_name"] for o in ora.objects(s, "IT_SRC", "VIEW")] == ["V"])
        check("columns and constraints", len(ora.columns(s, "IT_SRC", "T")) == 2 and ora.constraints(s, "IT_SRC", "T"))
        k = ora.khmer_round_trip(s)
        check("Khmer round trip", k["varchar2_ok"] and k["nvarchar2_ok"], k)
        ts = {t["name"]: t for t in ora.tablespaces(s)}
        check("tablespaces", ts["IT_TS"]["files"] == 2 and ts["IT_TS"]["max_size"] == 400 * 1024 ** 2, ts["IT_TS"])
        check("datafiles and owners", len(ora.datafiles(s, "IT_TS")) == 2 and ora.tablespace_owners(s, "IT_TS"))
        check("users and privileges", any(u["username"] == "IT_SRC" for u in ora.users(s)) and ora.user_privileges(s, "IT_SRC"))
        h = ora.health(s)
        check("health", all(c[1] != "fail" for c in h["checks"]), h["checks"])
        check("sessions, archive, performance", ora.sessions(s) and ora.archive(s)["mode"] and ora.performance(s))
    d = diagnostics.run_checks(ctx.docker, p)
    check("diagnostics", all(x["status"] != "fail" for x in d), d)

    # backup and restore through the original managers
    ok, msg, path = ctx.backup(p).execute_backup(p, backup_type="SCHEMA", custom_target="it_src", custom_prefix="ITBK", profile_name="it")
    check("backup (gzip)", ok and str(path).endswith(".gz"), msg)
    check("backup time saved on the right profile", ctx.config.get_profile("it")["last_backup"])
    ok, det, msg = ctx.restore(p).validate_dump_file(p, path.name)
    check("dump validation", ok, msg)
    twin = Path(folder) / path.name[:-3]
    twin.write_bytes(b"an unrelated dump with the same name")
    ok, msg = ctx.restore(p).execute_restore(p, path.name, {
        "mode": "SCHEMA", "schemas": "IT_SRC", "remap_schema_old": "it_src", "remap_schema_new": "it_copy",
        "table_exists_action": "SKIP", "new_user_password": "Given_Pw3x"}, profile_name="it")
    check("restore with new schema name", ok, msg)
    check("restore kept the other dump", twin.exists() and twin.read_bytes().startswith(b"an unrelated"))
    twin.unlink(missing_ok=True)
    a, b = migration.snapshot(p, "IT_SRC"), migration.snapshot(p, "IT_COPY")
    check("restored data matches", not migration.compare(a, b), migration.compare(a, b))
    with ora.session({**p, "username": "it_copy", "password": "Given_Pw3x"}) as s:
        check("restored schema has no DBA role", not [r for r in s.rows("SELECT granted_role FROM user_role_privs") if r["granted_role"] == "DBA"])
    ok, msg, path2 = ctx.backup(p).execute_backup(p, backup_type="TABLES", custom_target="IT_SRC.T", custom_prefix="ITPAR", compress=False,
                                                  extra={"parallel": 1, "filesize": "50M", "include": "", "content": "DATA_ONLY", "consistent": True})
    check("table backup, split files, data only", ok and "_01.DMP" in path2.name, msg)
    ok, msg, _ = ctx.backup(p).execute_backup(p, backup_type="SCHEMA", custom_target="x; touch /tmp/pwned", custom_prefix="BAD")
    ok2, msg2, _ = ctx.backup(p).execute_backup(p, backup_type="TABLES", custom_target="IT_SRC.T", custom_prefix="ITEDITION", compress=False, extra={"parallel": 2})
    check("parallel works, or Oracle's reason is shown", ok2 or "ORA-39094" in msg2, msg2)
    check("shell injection refused", not ok, msg)

    remote_checks(ctx, p, folder, path, path2, check)

    # cancel a running export: the job must be gone from the database too
    job = ctx.jobs.submit("cancel me", "backup", lambda j: ctx.backup(p).execute_backup(
        p, j.log, None, j.stop_event, "FULL", custom_prefix="ITCANCEL", compress=False))
    for _ in range(240):
        if any("Starting" in x for x in job.lines) or not job.active:
            break
        time.sleep(0.5)
    ctx.jobs.cancel(job.id)
    wait(job)
    time.sleep(5)
    with ora.session(p) as s:
        left = s.value("SELECT COUNT(*) FROM dba_datapump_jobs WHERE job_name LIKE 'TUFU_EXP%' AND state <> 'NOT RUNNING'")
    check("cancel stops the job in Oracle", job.state == "Cancelled" and left == 0, f"{job.state}, {left} left")

    # migration, schedule
    job = wait(ctx.jobs.submit("migrate", "migration", lambda j: migration.migrate(
        j, ctx, "it", "it2", ["IT_SRC"], {"IT_SRC": "IT_MIG"}, "Mig_Pw4xx")))
    check("migration verified", job.state in ("Completed", "Completed with warnings") and not job.result["report"][0]["differences"],
          job.error or job.result["report"])
    sch = scheduler.new_schedule(name="it", profile="it", backup_type="SCHEMA", target="IT_SRC", keep=1, retries=0)
    ctx.store.save_schedule(sch)
    states = []
    for _ in range(2):
        states.append(wait(ctx.jobs.submit("sched", "scheduled backup", lambda j: scheduler.run(j, ctx, sch["id"]))).state)
        time.sleep(1.2)
    mine = [f["name"] for f in dumpfiles.scan({folder: "it"}) if f["name"].startswith(scheduler.prefix(sch)) and "Dump" in f["kind"]]
    check("scheduled backup and retention", states == ["Completed"] * 2 and len({n.split(".")[0] for n in mine}) == 1 and path.exists(), mine)

    logs = "".join(f.read_text(encoding="utf-8") for f in (WORK / "data" / "logs").glob("*.log"))
    logs += "".join(ctx.store.job_log(j["id"]) for j in ctx.store.jobs())
    leaked = [x for x in (prof["password"], "Given_Pw3x", "Mig_Pw4xx", "Other-Pw2 y", "Far_Pw5xx", "Own_Pw6xx") if x in logs]
    check("no password in any log", not leaked, len(leaked))
    print(f"{sum(results)}/{len(results)} passed")
    return all(results)


def clean():
    ctx = context()
    if NAME in [c["name"] for c in ctx.docker.containers()]:
        ctx.docker.container_action("stop", NAME)
        ctx.docker.remove_container(NAME)
    if VOLUME in [v["name"] for v in ctx.docker.volumes()]:
        ctx.docker.remove_volume(VOLUME)
    ctx.store.close()
    shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    out = {"create": create, "attach": attach, "run": run, "remote": remote, "clean": clean}[sys.argv[1]]()
    sys.exit(0 if out in (True, None, "Completed", "Completed with warnings") else 1)
