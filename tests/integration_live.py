"""
Optional integration test against a DISPOSABLE Oracle container that it creates itself.
It is not found by 'unittest discover' and never touches containers it did not create.

    python tests/integration_live.py create   build a new database through the wizard's own code (10-30 min)
    python tests/integration_live.py attach   recreate the container around the same database, with a Windows dump folder
                                              (Docker Desktop may ask to share the folder: choose Yes)
    python tests/integration_live.py run      exercise SQL, backup, restore, migration, scheduler, monitoring
    python tests/integration_live.py remote   only the restore to another server, after 'run'
    python tests/integration_live.py full     a full backup to the end, every compression, a dump of 2 GB there and back
    python tests/integration_live.py pair     a second database in a second container, and a migration between the two
    python tests/integration_live.py clean    remove only the test containers, their volumes and their files
"""
import json
import os
import shutil
import sys
import threading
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
SECOND = NAME + "-2"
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


def create(name=NAME, state=STATE, folder="", image=IMAGE):
    from app.security.validate import generate_password
    from app.services.container_spec import GB, ContainerSpec, probe_image, reserved_ports, suggest_port
    from app.services.provision import provision
    WORK.mkdir(parents=True, exist_ok=True)
    ctx = context()
    assert name not in [c["name"] for c in ctx.docker.containers()], "Test container already exists: run 'clean' first."
    facts = probe_image(ctx.docker, image)
    spec = ContainerSpec(image=image, name=name, profile=facts.profile, version=facts.version, password=generate_password(),
                         host_port=suggest_port(1533, reserved_ports(ctx.docker.containers())), volume=name + "-data", dump_folder=folder,
                         memory=int(2.5 * GB), cpus=2, restart="no")
    saved = {}
    job = wait(ctx.jobs.submit("create", "container", lambda j: provision(
        j, ctx.docker, spec, facts, lambda p: saved.update(p) or "test")), echo=True)
    (WORK / f"{name}.log").write_text("\n".join(job.lines), encoding="utf-8")
    assert spec.password not in "\n".join(job.lines), "PASSWORD LEAKED INTO THE JOB LOG"
    assert spec.password not in json.dumps(ctx.docker.inspect("container", name)), "PASSWORD VISIBLE IN DOCKER INSPECT"
    if job.state in ("Completed", "Completed with warnings"):
        state.write_text(json.dumps(saved), encoding="utf-8")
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


def server_folder(p):
    """Where the "distant" server keeps dumps: the mapped folder, or the one that is filled with docker cp."""
    return p.get("container_dump_path") or "/opt/oracle/oradata/it_dump"


def remote_checks(ctx, p, folder, path, path2, check):
    from app.services import migration
    from app.services import oracle_service as ora
    # restore over the network only: the same database, but without telling the application about its container
    from app.services import remote_restore as rr
    far = {**p, "container": "", "windows_dump_path": "", "container_dump_path": ""}
    with ora.session(p) as s:
        s.run(f"CREATE OR REPLACE DIRECTORY IT_REMOTE AS '{server_folder(p)}'")
        for u in ("IT_FAR", "IT_OWN", "IT_CANCEL"):
            if s.value("SELECT COUNT(*) FROM dba_users WHERE username=:u", u=u):
                s.run(f"DROP USER {u} CASCADE")
        check("remote: folders listed", "IT_REMOTE" in [x["name"] for x in rr.directories(s)])
    opts = {"mode": "SCHEMA", "schemas": "IT_SRC", "remap_schema_old": "IT_SRC", "remap_schema_new": "IT_FAR", "new_user_password": "Far_Pw5xx"}
    box = lambda: ctx.docker.call(["exec", NAME, "ls", server_folder(p)])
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


class Proxy:
    """Stands between the application and the test database, to cut the network or to add TLS."""
    def __init__(self, target, address="127.0.0.2", tls=None):
        import socket
        self.target, self.tls, self.cut_after, self.cuts, self.bytes = target, tls, 0, 0, 0
        self.server = socket.create_server((address, 0))
        self.address, self.port = self.server.getsockname()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        import socket
        while True:
            try:
                a = self.server.accept()[0]
            except OSError:
                return
            try:
                a = self.tls.wrap_socket(a, server_side=True) if self.tls else a
                b = socket.create_connection(("127.0.0.1", self.target))
            except OSError:
                a.close()
                continue
            for x, y in ((a, b), (b, a)):
                threading.Thread(target=self._copy, args=(x, y, a, b), daemon=True).start()

    def _copy(self, x, y, a, b):
        import socket
        try:
            while data := x.recv(65536):
                self.bytes += len(data)
                if self.cut_after and self.bytes > self.cut_after:
                    self.cut_after, self.cuts = 0, self.cuts + 1
                    break
                y.sendall(data)
        except OSError:
            pass
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def network_checks(ctx, p, folder, check):
    """Backup of a 'distant' database, a broken network in both directions, and TLS."""
    import datetime
    import ssl
    from app.services import migration
    from app.services import oracle_service as ora
    from app.services import remote_backup as rb
    from app.services import remote_restore as rr
    home = WORK / "remote backups"
    home.mkdir(exist_ok=True)
    proxy = Proxy(int(p["port"]))
    far = {**p, "container": "", "windows_dump_path": "", "container_dump_path": "", "host": proxy.address, "port": proxy.port}
    with ora.session(p) as s:
        s.run(f"CREATE OR REPLACE DIRECTORY IT_REMOTE AS '{server_folder(p)}'")
        for u in ("IT_NET", "IT_BIG"):
            if s.value("SELECT COUNT(*) FROM dba_users WHERE username=:u", u=u):
                s.run(f"DROP USER {u} CASCADE")
    ora.execute_all(p, ora.sql_create_user("it_big", "Big_Pw7xx", "it_ts", "temp", "UNLIMITED", ["CREATE SESSION", "CREATE TABLE"]) + [
        "CREATE TABLE it_big.b (id NUMBER PRIMARY KEY, r RAW(2000))",
        "BEGIN FOR i IN 1..16000 LOOP INSERT INTO it_big.b VALUES (i, UTL_RAW.CAST_TO_RAW(DBMS_RANDOM.STRING('P', 1500))); END LOOP; COMMIT; END;"])
    box = lambda: str(ctx.docker.call(["exec", NAME, "ls", server_folder(p)]))
    before = box()

    def save(title, o, who=far, allow=True):
        return wait(ctx.jobs.submit(title, "backup", lambda j: rb.backup(j, who, "IT_REMOTE", str(home), o, allow)))
    schema = {"mode": "SCHEMA", "target": "it_big", "prefix": "FAR", "compression": "GZIP", "consistent": True}
    job = save("not allowed", schema, allow=False)
    check("network: unencrypted copy needs consent", job.state == "Failed" and "not encrypted" in job.error and box() == before, job.error)
    proxy.bytes, proxy.cut_after = 0, 9_000_000
    job = save("backup with a broken network", schema)
    check("network: remote backup survives a cut", job.state.startswith("Completed") and proxy.cuts == 1 and "Connected again" in "\n".join(job.lines), (job.error, proxy.cuts, list(job.lines)[-6:]))
    check("network: nothing left on the server", box() == before, box())
    path = job.result
    proxy.bytes, proxy.cut_after = 0, 9_000_000
    job = wait(ctx.jobs.submit("restore with a broken network", "restore", lambda j: rr.restore(
        j, far, "IT_REMOTE", [path], {"mode": "SCHEMA", "schemas": "IT_BIG", "remap_schema_old": "IT_BIG", "remap_schema_new": "IT_NET", "new_user_password": "Net_Pw8xx"}, allow_plain=True)))
    check("network: restore survives a cut", job.state.startswith("Completed") and proxy.cuts == 2, (job.error, proxy.cuts, list(job.lines)[-6:]))
    same = migration.compare(migration.snapshot(p, "IT_BIG"), migration.snapshot(p, "IT_NET"))
    with ora.session(p) as s:
        differ = s.value("SELECT COUNT(*) FROM (SELECT * FROM it_big.b MINUS SELECT * FROM it_net.b)")
    check("network: every row is identical", not same and differ == 0, (same, differ))
    for title, o in (("tables, structure only", {"mode": "TABLES", "target": "it_big.b", "content": "METADATA_ONLY", "prefix": "FARTAB"}),
                     ("data only, older version", {"mode": "SCHEMA", "target": "it_net", "content": "DATA_ONLY", "version": "12.1", "exclude": "", "prefix": "FARDATA"})):
        job = save(title, o)
        check(f"network: backup, {title}", job.state.startswith("Completed") and [x for x in job.lines if "WARNING" in x] == [x for x in job.lines if "not encrypted" in x] and Path(job.result).stat().st_size > 1000, (job.error, list(job.lines)[-4:]))
    job = save("missing schema", {**schema, "target": "nope"})
    check("network: missing schema is refused", job.state == "Failed" and "does not exist" in job.error, job.error)
    job = ctx.jobs.submit("cancelled", "backup", lambda j: rb.backup(j, far, "IT_REMOTE", str(home), {**schema, "mode": "FULL", "prefix": "FARCANCEL"}, True))
    while job.active and not any("Processing" in x or "Starting" in x for x in job.lines):
        time.sleep(0.2)
    ctx.jobs.cancel(job.id)
    wait(job)
    check("network: cancelled backup leaves nothing", job.state == "Cancelled" and box() == before and not list(home.glob("FARCANCEL*")) and not list(home.glob("*.part")), (job.state, box()))

    # TLS: the certificate must be checked
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key, now = rsa.generate_private_key(65537, 2048), datetime.datetime.now(datetime.timezone.utc)
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(1).not_valid_before(now - datetime.timedelta(1))
            .not_valid_after(now + datetime.timedelta(2)).add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
            .add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
    (WORK / "wallet").mkdir(exist_ok=True)
    (WORK / "server.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (WORK / "wallet" / "ewallet.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    context_ = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context_.load_cert_chain(WORK / "server.pem")
    tls = Proxy(int(p["port"]), "127.0.0.1", context_)
    safe = {**far, "host": "localhost", "port": tls.port, "protocol": "TCPS", "wallet": str(WORK / "wallet")}
    for title, prof, good in (("trusted certificate", safe, True), ("unknown certificate", {**safe, "wallet": ""}, False), ("wrong server name", {**safe, "host": "127.0.0.1"}, False)):
        try:
            with ora.session(prof) as s:
                worked, why = s.value("SELECT 1 FROM dual") == 1, ""
        except ora.OracleError as e:
            worked, why = False, str(e)
        check(f"TLS: {title} is {'accepted' if good else 'refused'}", worked == good, why)
    for x in (proxy, tls):
        x.server.close()


def network():
    """Only the checks with a broken network and TLS. Needs the database and the folders that 'run' made."""
    ctx, results = context(), []
    p = {**json.loads(STATE.read_text(encoding="utf-8")), "name": "it"}

    def check(title, ok, detail=""):
        results.append(bool(ok))
        print("PASS" if ok else "FAIL", title, "|", str(detail)[:300].replace("\n", " / "), flush=True)
    network_checks(ctx, p, None, check)
    print(f"{sum(results)}/{len(results)} passed")
    return all(results)


def schedule():
    """Windows itself starts one backup of the test database. Uses a task, a password entry and a data folder of its own, and removes the first two."""
    import datetime
    import subprocess
    import xml.sax.saxutils as sx
    from app.services import scheduler
    prof, name, data = json.loads(STATE.read_text(encoding="utf-8")), "tufu-it-schedule", WORK / "scheduled data"
    data.mkdir(exist_ok=True)
    os.environ["TUFU_DATA_DIR"] = str(data)
    del os.environ["TUFU_MEMORY_CREDENTIALS"]        # the new process has to find the password in the real Credential Manager
    ctx = context()
    before = {j["id"] for j in ctx.store.jobs()}         # a repeated test must not take the old result for the new one
    s = scheduler.new_schedule(name="it schedule", profile=name, backup_type="SCHEMA", target="IT_SRC", keep=2, retries=0)
    start = datetime.datetime.now() + datetime.timedelta(seconds=75)
    s.update(time=f"{start:%H:%M}", start=f"{start:%Y-%m-%d}", enabled=True)
    program, arguments = scheduler.launch_command(s["id"])
    wrapper = WORK / "run.cmd"       # only to give the task the test's data folder
    wrapper.write_text(f'@set "TUFU_DATA_DIR={data}"\r\n@cd /d "{ROOT}"\r\n@"{program}" {arguments}\r\n', encoding="utf-8")
    ok, job, task = False, None, {}
    try:
        ctx.config.save_profile(name, dict(prof))
        ctx.store.save_schedule(s)
        with __import__("unittest.mock").mock.patch.object(scheduler, "launch_command", return_value=(str(wrapper), "")):
            scheduler.register(s)
        task = scheduler.os_tasks()[s["id"]]
        print("registered; Windows says next run:", task["next"], "expected:", scheduler.next_run(s), flush=True)
        for _ in range(140):
            time.sleep(2)
            job = next((j for j in ctx.store.jobs() if j["kind"] == "scheduled backup" and j["ended"] and j["id"] not in before), None)
            if job:
                break
        time.sleep(3)
        task = scheduler.os_tasks()[s["id"]]
        print("job:", job and (job["state"], job["error"]), "| last run:", task["last"], "| result:", task["result"])
        ok = bool(job) and job["state"] == "Completed" and task["result"] == "0"
        shutil.copy2(wrapper, WORK / "run.txt")
    finally:
        scheduler.unregister(s["id"])
        ctx.config.store.delete(name)       # only the test's own entry in Credential Manager
    left = s["id"] in scheduler.os_tasks()
    print("PASS" if ok and not left else "FAIL", "Windows ran the schedule; task left behind:", left)
    return ok and not left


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
    network_checks(ctx, p, folder, check)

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
    leaked = [x for x in (prof["password"], "Given_Pw3x", "Mig_Pw4xx", "Other-Pw2 y", "Far_Pw5xx", "Own_Pw6xx", "Big_Pw7xx", "Net_Pw8xx") if x in logs]
    check("no password in any log", not leaked, len(leaked))
    print(f"{sum(results)}/{len(results)} passed")
    return all(results)


def checker(results):
    def check(title, ok, detail=""):
        results.append(bool(ok))
        print(time.strftime("%H:%M:%S"), "PASS" if ok else "FAIL", title, "|", str(detail)[:300].replace("\n", " / "), flush=True)
    return check


def full():
    """The parts that 'run' leaves out because they are slow. Needs the mapped folder of 'attach', and 7 GB of free disk space."""
    from app.services import migration
    from app.services import oracle_service as ora
    ctx, results = context(), []
    p, check = {**json.loads(STATE.read_text(encoding="utf-8")), "name": "it"}, checker(results)
    ctx.config.save_profile("it", dict(p))
    folder = Path(p["windows_dump_path"])
    new = {"new_user_password": "Full_Pw9xx", "table_exists_action": "SKIP"}

    def save(kind, target="", prefix="ITFULL", **k):
        lines, start = [], time.time()
        ok, msg, path = ctx.backup(p).execute_backup(p, lines.append, None, None, kind, target, prefix, profile_name="it", **k)
        return ok, f"{msg} | {time.time() - start:.0f} s | {path and path.stat().st_size / 1e6:.1f} MB", path, "\n".join(lines)

    def drop(*users):
        with ora.session(p) as s:
            for u in users:
                if s.value("SELECT COUNT(*) FROM dba_users WHERE username=:u", u=u):
                    s.run(f"DROP USER {u} CASCADE")

    def back(path, source, target):
        ok, msg = ctx.restore(p).execute_restore(p, path.name, {**new, "mode": "SCHEMA", "schemas": source, "remap_schema_old": source, "remap_schema_new": target}, profile_name="it")
        return (migration.compare(migration.snapshot(p, source), migration.snapshot(p, target)) if ok else ["restore failed"]), msg

    # a small schema with Khmer text, and one with 2 GB of rows
    drop("IT_FS", "IT_FC", "IT_HUGE", "IT_HUGE2")
    with ora.session(p) as s:
        if s.value("SELECT COUNT(*) FROM dba_tablespaces WHERE tablespace_name='IT_BIGTS'"):
            s.run("DROP TABLESPACE IT_BIGTS INCLUDING CONTENTS AND DATAFILES")
    ora.execute_all(p, [ora.sql_create_tablespace("it_bigts", "/opt/oracle/oradata/it_big01.dbf", "200M", "200M", "6G")])
    for u in ("it_fs", "it_huge"):
        ora.execute_all(p, ora.sql_create_user(u, "Full_Pw9xx", "it_bigts", "temp", "UNLIMITED", ["CREATE SESSION", "CREATE TABLE"]))
    ora.execute_all(p, ["CREATE TABLE it_fs.t (id NUMBER PRIMARY KEY, name VARCHAR2(200 CHAR))",
                        f"BEGIN INSERT INTO it_fs.t SELECT level, '{ora.KHMER_SAMPLE}' || level FROM dual CONNECT BY level <= 20000; COMMIT; END;"])
    ora.execute_all(p, ["CREATE TABLE it_huge.b (id NUMBER, r RAW(2000)) NOLOGGING",
                        "BEGIN FOR i IN 1..10000 LOOP INSERT INTO it_huge.b VALUES (i, UTL_RAW.CAST_TO_RAW(DBMS_RANDOM.STRING('P', 2000))); END LOOP; COMMIT; END;",
                        "BEGIN FOR i IN 1..99 LOOP INSERT /*+ APPEND */ INTO it_huge.b SELECT id + i * 10000, UTL_RAW.CONCAT(UTL_RAW.CAST_FROM_BINARY_INTEGER(i), UTL_RAW.SUBSTR(r, 5)) FROM it_huge.b WHERE id <= 10000; COMMIT; END LOOP; END;"])

    # every compression, each restored under a new name
    for form, ending in (("GZIP", ".gz"), ("ZIP", ".zip"), ("ORACLE_NATIVE", (".gz", ".DMP")), ("METADATA_ONLY", ".DMP")):
        ok, msg, path, log = save("SCHEMA", "it_fs", "ITZ" + form[:4], compress_format=form)
        diff, why = back(path, "IT_FS", "IT_FC") if ok else ([msg], "")
        check(f"compression {form}: backup and restore", ok and path.name.endswith(ending) and not diff, (msg, diff, why))
        drop("IT_FC")

    ok, msg, path, log = save("FULL")
    check("full backup to the end", ok and "successfully completed" in log, (msg, log[-300:]))
    if ok:
        good, _, why = ctx.restore(p).validate_dump_file(p, path.name)
        check("full backup: file is a valid dump", good, why)
        diff, why = back(path, "IT_FS", "IT_FC")
        check("one schema out of the full backup", not diff, (diff, why))
        path.unlink()
    drop("IT_FC")

    ok, msg, path, log = save("SCHEMA", "it_huge", "ITHUGE", compress=False)
    check("2 GB: backup", ok and path.stat().st_size > 1.9e9, msg)
    start = time.time()
    diff, why = back(path, "IT_HUGE", "IT_HUGE2") if ok else (["no dump"], "")
    with ora.session(p, 600) as s:
        total = lambda u: s.value(f"SELECT SUM(ORA_HASH(id || RAWTOHEX(UTL_RAW.SUBSTR(r, 1, 900)))) || '/' || COUNT(*) FROM {u}.b")
        same = not diff and total("it_huge") == total("it_huge2")
    check("2 GB: restore, every row is the same", same, (diff, why, f"{time.time() - start:.0f} s"))
    if path:
        path.unlink(missing_ok=True)
    drop("IT_HUGE", "IT_HUGE2", "IT_FS")
    ora.execute_all(p, ["DROP TABLESPACE IT_BIGTS INCLUDING CONTENTS AND DATAFILES"])
    print(f"{sum(results)}/{len(results)} passed; left in the folder: {[f.name for f in folder.iterdir() if f.name.startswith(('ITZ', 'ITFULL', 'ITHUGE'))]}")
    return all(results)


def pair():
    """TUFU_IT_IMAGE2 selects the image of the second database, for example 19c."""
    from app.services import migration
    from app.services import oracle_service as ora
    state, results = WORK / "state2.json", []
    check = checker(results)
    if not state.exists():
        made = create(SECOND, state, "" if os.environ.get("TUFU_IT_NO_FOLDER") else str(WORK / "dump second"), os.environ.get("TUFU_IT_IMAGE2", IMAGE))
        check("second database created next to the first", made in ("Completed", "Completed with warnings"), made)
        if not results[-1]:
            return False
    ctx = context()
    for name, file in (("it", STATE), ("second", state)):
        ctx.config.save_profile(name, json.loads(file.read_text(encoding="utf-8")))
    a, b = ctx.profile("it"), ctx.profile("second")
    with ora.session(a) as x, ora.session(b) as y:
        print("from", ora.database_info(x)["version"], "to", ora.database_info(y)["version"], flush=True)
        for s, u in ((x, "IT_MOVE"), (y, "IT_MOVE"), (y, "IT_MOVED")):
            if s.value("SELECT COUNT(*) FROM dba_users WHERE username=:u", u=u):
                s.run(f"DROP USER {u} CASCADE")
        if not x.value("SELECT COUNT(*) FROM dba_tablespaces WHERE tablespace_name='IT_ONLY_A'"):
            x.run(ora.sql_create_tablespace("it_only_a", "/opt/oracle/oradata/it_only_a.dbf", "20M", "10M", "200M"))
    ora.execute_all(a, ora.sql_create_user("it_move", "Move_Pw1xx", "it_only_a", "temp", "UNLIMITED", ["CREATE SESSION", "CREATE TABLE", "CREATE VIEW", "CREATE SEQUENCE", "CREATE PROCEDURE", "CREATE TRIGGER"]))
    ora.execute_all(a, ["CREATE TABLE it_move.parent (id NUMBER PRIMARY KEY, name VARCHAR2(200 CHAR), n NVARCHAR2(200), c CLOB, d DATE, x BLOB)",
                        "CREATE TABLE it_move.child (id NUMBER PRIMARY KEY, p NUMBER REFERENCES it_move.parent(id))",
                        f"INSERT INTO it_move.parent SELECT level, '{ora.KHMER_SAMPLE}' || level, '{ora.KHMER_SAMPLE}', TO_CLOB('{ora.KHMER_SAMPLE}') || RPAD('x', 3000, 'x'), DATE '2026-01-01' + level, UTL_RAW.CAST_TO_RAW('b' || level) FROM dual CONNECT BY level <= 5000",
                        "INSERT INTO it_move.child SELECT level, MOD(level, 5000) + 1 FROM dual CONNECT BY level <= 20000",
                        "CREATE INDEX it_move.i ON it_move.child(p)", "CREATE SEQUENCE it_move.q START WITH 500",
                        "CREATE VIEW it_move.v AS SELECT p.name, COUNT(*) k FROM parent p JOIN child c ON c.p = p.id GROUP BY p.name",
                        "CREATE VIEW it_move.w AS SELECT id FROM it_move.parent",       # names its schema: breaks when the schema gets a new name
                        "CREATE FUNCTION it_move.f RETURN NUMBER IS k NUMBER; BEGIN SELECT COUNT(*) INTO k FROM parent; RETURN k; END;"])
    for title, mapping, expected in (("same name", {}, []), ("new name", {"IT_MOVE": "IT_MOVED"}, ["1 newly invalid object(s): VIEW W"])):
        job = wait(ctx.jobs.submit("pair", "migration", lambda j: migration.migrate(j, ctx, "it", "second", ["IT_MOVE"], mapping, "Moved_Pw2xx")))
        check(f"between two containers, {title}", job.state in ("Completed", "Completed with warnings") and job.result["report"][0]["differences"] == expected
              and any("correct it there" in x for x in job.lines) == bool(expected), job.error or (job.state, job.result["report"], [x for x in job.lines if "warning]" in x]))
    sums = ("SELECT COUNT(*) || '/' || SUM(ORA_HASH(name)) || '/' || SUM(ORA_HASH(n)) || '/' || SUM(DBMS_LOB.GETLENGTH(c)) || '/' || SUM(ORA_HASH(TO_CHAR(SUBSTR(c, 1, 200))))"
            " || '/' || SUM(ORA_HASH(d)) || '/' || SUM(ORA_HASH(UTL_RAW.CAST_TO_VARCHAR2(DBMS_LOB.SUBSTR(x, 100)))) FROM {}.parent")
    with ora.session(a) as x, ora.session(b) as y:
        have = [x.value(sums.format("it_move")), y.value(sums.format("it_move")), y.value(sums.format("it_moved"))]
        check("text, Khmer, CLOB, BLOB and dates are the same", len(set(have)) == 1, have)
        check("function and view work in the target", y.value("SELECT it_moved.f FROM dual") == 5000 and y.value("SELECT COUNT(*) FROM it_moved.v") == 5000)
        check("rows arrived", have[0].startswith("5000/"), have[0])
        check("no DBA role in the target", not y.value("SELECT COUNT(*) FROM dba_role_privs WHERE grantee IN ('IT_MOVE', 'IT_MOVED') AND granted_role = 'DBA'"))
    with ora.session({**b, "username": "it_moved", "password": "Moved_Pw2xx"}) as y:
        check("the new password works", y.value("SELECT USER FROM dual") == "IT_MOVED")
    print(f"{sum(results)}/{len(results)} passed")
    return all(results)


def clean():
    ctx = context()
    for name in (NAME, SECOND):
        if name in [c["name"] for c in ctx.docker.containers()]:
            ctx.docker.container_action("stop", name)
            ctx.docker.remove_container(name)
        if name + "-data" in [v["name"] for v in ctx.docker.volumes()]:
            ctx.docker.remove_volume(name + "-data")
    ctx.store.close()
    shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    out = {"create": create, "attach": attach, "run": run, "remote": remote, "network": network, "schedule": schedule, "full": full, "pair": pair, "clean": clean}[sys.argv[1]]()
    sys.exit(0 if out in (True, None, "Completed", "Completed with warnings") else 1)
