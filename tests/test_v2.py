"""Unit tests of version 2. No Docker, Oracle, Task Scheduler or Credential Manager is touched."""

import helpers  # first: isolates settings and credentials
import datetime
import gzip
import io
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from app.backup_manager import BackupManager
from app.config_manager import SecureConfigManager
from app.core.jobs import CANCELLED, COMPLETED, FAILED, INTERRUPTED, WARNINGS, JobFailed, JobManager
from app.core.store import Store
from app.docker_manager import DockerManager, connect_string
from app.logger import logger
from app.oracle_manager import OracleManager
from app.restore_manager import RestoreManager
from app.security import validate
from app.security.credentials import MemoryStore
from app.services import container_spec as cs
from app.services import diagnostics, dumpfiles, export, migration, provision, scheduler
from app.services import oracle_service as ora
from app.services.docker_service import DockerError, DockerService, database_storage, guess_oracle_version, local_time, oracle_version_from_env, parse_size
from app.utils import mask_password
from helpers import IGNORES_CASE, FakeDocker, make_link

GB = 1024 ** 3
SECRET = "S3cret_Value99"


class Temp(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._t.name)
        self.addCleanup(self._t.cleanup)


def spec(**kw):
    s = dict(image="hunsreng/oracle12c:tufu", name="ora-new", password=SECRET, volume="ora-new-data", version="12c", memory=3 * GB, cpus=2, host_port=15999)
    s.update(kw)
    return cs.ContainerSpec(**s)


class TestDockerDetection(unittest.TestCase):
    def test_docker_command_missing(self):
        d = DockerService("no-such-docker-command")
        info = d.engine_info()
        self.assertFalse(info["running"])
        self.assertTrue(info["error"])

    def test_engine_not_running(self):
        d = DockerService("docker")
        with mock.patch.object(d, "run_docker_command", return_value=(1, "", "failed to connect to the docker API")):
            self.assertFalse(d.engine_info()["running"])

    def test_version_detection(self):
        for text, want in {"hunsreng/oracle12c:tufu": "12c", "princetufu/oracle19c:tufu": "19c", "container-registry.oracle.com/database/enterprise:21.3.0.0": "21c",
                           "gvenzl/oracle-free:23-slim": "23ai", "postgres:12": "", "nginx": ""}.items():
            self.assertEqual(guess_oracle_version(text), want, text)
        self.assertEqual(oracle_version_from_env({"ORACLE_HOME": "/opt/oracle/product/19c/dbhome_1"}), "19c")
        self.assertEqual(oracle_version_from_env({"ORACLE_HOME": "/opt/oracle/product/12.2.0.1/dbhome_1"}), "12c")

    def test_docker_times_are_shown_in_local_time(self):
        want = datetime.datetime(2026, 12, 26, 4, 55, tzinfo=datetime.timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
        self.assertEqual(local_time("2026-12-26T04:55:47.123456789Z"), want)
        self.assertEqual(local_time("0001-01-01T00:00:00Z"), "")

    def test_parse_size(self):
        self.assertEqual(parse_size("1GiB"), GB)
        self.assertEqual(parse_size("nonsense"), 0)

    def test_storage_inside_container_is_recognised(self):
        dump_only = [{"type": "bind", "source": "C:\\x", "target": "/opt/oracle/oradata/dpdump"}]
        self.assertEqual(database_storage(dump_only, "12c", {}), "container")
        self.assertEqual(database_storage([{"type": "volume", "source": "v", "target": "/opt/oracle/oradata"}], "12c", {}), "volume")
        self.assertEqual(database_storage([{"type": "bind", "source": "v", "target": "/opt/oracle/oradata"}], "19c", {}), "folder")


class TestImageProbe(unittest.TestCase):
    META = json.dumps([{"Config": {"Env": ["ORACLE_HOME=/opt/oracle/product/12.2.0.1/dbhome_1", "RUN_FILE=runOracle.sh"], "ExposedPorts": {"1521/tcp": {}, "5500/tcp": {}}}}])

    def test_reads_scripts(self):
        d = FakeDocker([(["image", "inspect"], 0, self.META), (["inspect"], 0, self.META),
                        (["run"], 0, "DIR=/opt/oracle/oradata\nVAR=ORACLE_PWD\nVAR=ORACLE_SID\n")])
        f = cs.probe_image(d, "hunsreng/oracle12c:tufu")
        self.assertEqual((f.profile, f.version, f.verified, f.data_path_exists), ("official", "12c", True, True))
        self.assertTrue(f.supports("ORACLE_SID"))
        self.assertFalse(f.supports("ORACLE_EDITION"))
        run = next(c for c in d.calls if c[0] == "run")
        self.assertIn("--rm", run)
        self.assertIn("none", run)       # no network

    def test_unknown_is_not_claimed(self):
        d = FakeDocker([(["image", "inspect"], 0, self.META), (["inspect"], 0, self.META), (["run"], 1, "no shell")])
        f = cs.probe_image(d, "hunsreng/oracle12c:tufu")
        self.assertFalse(f.verified)
        self.assertIsNone(f.supports("ORACLE_SID"))


class TestContainerConfiguration(Temp):
    def test_password_is_nowhere(self):
        for s in (spec(), spec(password_in_env=True)):
            texts = [" ".join(s.create_args()), " ".join(s.create_args(True)), cs.preview_command(s), cs.powershell_script(s), cs.compose_yaml(s), json.dumps(s.template(), default=str)]
            for t in texts:
                self.assertNotIn(SECRET, t)
        self.assertEqual(spec().secret_env(), {})
        self.assertIn(SECRET, spec(password_in_env=True).secret_env().values())

    def test_localhost_by_default(self):
        self.assertIn("127.0.0.1:15999:1521", spec().create_args())
        self.assertIn("0.0.0.0:15999:1521", spec(lan_access=True).create_args())

    def test_khmer_and_spaces_stay_one_argument(self):
        folder = "D:\\ទិន្នន័យ Oracle\\dump files"
        a = spec(dump_folder=folder).create_args()
        self.assertIn(f"type=bind,source={folder},target=/opt/oracle/dpdump", a)
        self.assertIn(f"'type=bind,source={folder},target=/opt/oracle/dpdump'", cs.preview_command(spec(dump_folder=folder)))

    def test_injection_is_refused(self):
        for bad in ("x; rm -rf /", "$(id)", "--privileged", "a b", ""):
            with self.assertRaises(ValueError, msg=bad):
                spec(name=bad).create_args()
        for bad in ("img; id", "--rm", "a b", "$(x)"):
            with self.assertRaises(ValueError, msg=bad):
                spec(image=bad).create_args()

    def test_powershell_quoting(self):
        self.assertIn("O''Brien", cs.preview_command(spec(dump_folder="C:\\O'Brien\\$(calc)"), "powershell"))

    def test_host_name_has_no_underscore(self):
        a = spec(name="my_ora").create_args()
        self.assertEqual(a[a.index("--hostname") + 1], "my-ora")

    def test_template_round_trip(self):
        t = cs.ContainerSpec.from_template(json.loads(json.dumps(spec(dump_folder="C:\\x").template())))
        self.assertEqual((t.dump_folder, t.volume, t.password), ("C:\\x", "ora-new-data", ""))


class TestPreflight(Temp):
    def checks(self, s, docker=None, busy=False):
        with mock.patch.object(cs, "port_in_use", side_effect=lambda p: busy and p == 15999), mock.patch.object(cs, "shared_folders", return_value=None):
            return {c.title: c for c in cs.preflight(docker or FakeDocker(), s, None)}

    def folder(self, **files):
        for name in files.get("names", []):
            p = self.dir / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        return str(self.dir)

    def test_good_configuration(self):
        bad = [c for c in self.checks(spec(dump_folder=str(self.dir))).values() if c.status == "fail" and "free" not in c.detail]
        self.assertEqual(bad, [])

    def test_engine_down_stops(self):
        d = FakeDocker()
        d.engine_info = lambda: {"running": False, "error": "down"}
        self.assertEqual([c.status for c in cs.preflight(d, spec())], ["fail"])

    def test_missing_image_and_name_clash(self):
        d = FakeDocker()
        d.known_images, d.boxes = [], [{"name": "ORA-NEW", "ports": [], "mounts": []}]
        c = self.checks(spec(), d)
        self.assertEqual((c["Image"].status, c["Container name"].status), ("fail", "fail"))

    def test_port_conflicts(self):
        self.assertEqual(self.checks(spec(), busy=True)["Port 15999"].status, "fail")
        self.assertEqual(self.checks(spec(extra_ports=[(15999, 8080)]))["Port 15999"].status, "fail")
        with mock.patch.object(cs, "port_in_use", return_value=False):
            self.assertEqual(cs.suggest_port(1521, {1521: "a", 1522: "b"}), 1523)

    def test_existing_database_is_protected(self):
        f = self.folder(names=["ORCLCDB/control01.ctl", "ORCLCDB/system01.dbf"])
        self.assertEqual(self.checks(spec(storage="folder", data_folder=f))["Existing database"].status, "fail")
        self.assertEqual(self.checks(spec(storage="folder", data_folder=f, reuse_database=True))["Existing database"].status, "warning")   # version unknown
        self.folder(names=["dbconfig/ORCLCDB/oratab"])
        tab = self.dir / "dbconfig/ORCLCDB/oratab"
        tab.write_text("#\nORCLCDB:/opt/oracle/product/12.2.0.1/dbhome_1:N\n")
        self.assertEqual(self.checks(spec(storage="folder", data_folder=f, reuse_database=True))["Existing database"].status, "ok")
        c = self.checks(spec(storage="folder", data_folder=f, reuse_database=True, version="19c"))["Existing database"]
        self.assertEqual(c.status, "fail")
        self.assertIn("12.2.0.1", c.detail)
        self.assertEqual(self.checks(spec(storage="folder", data_folder=f, reuse_database=True, sid="OTHER"))["Existing database"].status, "fail")

    def test_same_release(self):
        for a, b, same in (("12.2.0.1", "12.2.0.1", True), ("12.1.0.2", "12.2.0.1", False), ("12.2.0.1", "12", True), ("19.3.0", "19", True), ("12.2.0.1", "19.3.0", False)):
            self.assertEqual(cs.same_release(a, b), same, (a, b))

    def box(self, source, target="/opt/oracle/oradata", name="old"):
        return {"name": name, "ports": [], "mounts": [{"type": "bind", "source": str(source), "target": target}]}

    def mapped(self, boxes, **kw):
        return [c.status for c in cs.check_mapped_folders(spec(**kw), boxes)]

    def test_two_containers_never_share_database_files(self):
        data = self.dir / "Data"
        (data / "sub").mkdir(parents=True)
        for mine in (data, str(data).upper() if IGNORES_CASE else str(data) + "//", str(data).replace("\\", "/") + "/", data / "sub", self.dir, data / "." / "sub" / ".."):
            self.assertIn("fail", self.mapped([self.box(data)], storage="folder", data_folder=str(mine)), mine)
        self.assertEqual(self.mapped([self.box(data)], storage="folder", data_folder=str(self.dir / "Data2")), ["ok"])

    def test_junction_to_database_files_is_found(self):
        real, link = self.dir / "real", self.dir / "link"
        real.mkdir()
        make_link(real, link)
        self.addCleanup(os.rmdir if os.name == "nt" else os.remove, link)
        self.assertIn("fail", self.mapped([self.box(real)], storage="folder", data_folder=str(link)))

    def test_database_and_dump_folders_stay_apart(self):
        data = str(self.dir / "d")
        for dump in (data, str(self.dir / "d" / "dpdump"), str(self.dir)):
            self.assertIn("fail", self.mapped([], storage="folder", data_folder=data, dump_folder=dump), dump)
        self.assertIn("fail", self.mapped([self.box(data)], dump_folder=str(self.dir / "d" / "x")))     # another container's database
        self.assertEqual(self.mapped([self.box(data, "/opt/oracle/dpdump")], dump_folder=data), ["warning"])   # shared dump folder: allowed, but said
        self.assertIn("fail", self.mapped([], dump_folder=data, extra_mounts=[(data.upper() if IGNORES_CASE else data + "/", "/x", False)]))

    def test_volumes_and_drives(self):
        other = {"name": "o", "ports": [], "mounts": [{"type": "volume", "source": "v1", "target": "/opt/oracle/oradata"}]}
        self.assertEqual(self.mapped([other], extra_mounts=[("v1", "/x", False)]), ["fail"])
        self.assertIn("fail", self.mapped([], storage="folder", data_folder=self.dir.anchor))

    def test_unmeasured_memory_is_not_invented(self):
        from app.services import host
        with mock.patch.object(host.api, "memory", return_value=None):
            r = host.host_resources()
            self.assertEqual((r["ram_total"], r["ram_free"], r["ram_percent"]), (None, None, None))
            self.assertEqual(self.checks(spec())["Free memory"].status, "warning")
        rec = cs.recommend_resources(0, 0, None, None)
        self.assertEqual((rec["memory"], rec["tight"]), (2 * GB, False))
        with mock.patch.object(host.api, "cpu_times", return_value=None):
            self.assertIsNone(host.CpuMeter().percent())
        with mock.patch.object(host.api, "cpu_times", side_effect=[(0, 0), (50, 100)]):
            self.assertEqual(host.CpuMeter().percent(), 50)

    def test_unfinished_database_is_protected(self):
        f = self.folder(names=["ORCLCDB/readme.txt"])
        self.assertEqual(self.checks(spec(storage="folder", data_folder=f))["Existing database"].status, "fail")

    def test_volume_content(self):
        d = FakeDocker([(["volume", "ls"], 0, '{"Name":"ora-new-data","Driver":"local"}'), (["run"], 0, "DB=ORCLCDB\nOTHER=dbconfig\nDONE")])
        with mock.patch.object(d, "volumes", return_value=[{"name": "ora-new-data"}]):
            self.assertEqual(self.checks(spec(), d)["Existing database"].status, "fail")
            self.assertIn("readonly", next(c for c in d.calls if c[0] == "run")[7])

    def test_unreadable_volume_is_not_called_empty(self):
        d = FakeDocker([(["run"], 1, "error")])
        with mock.patch.object(d, "volumes", return_value=[{"name": "ora-new-data"}]):
            c = self.checks(spec(), d)
        self.assertEqual(c["Database volume"].status, "fail")
        self.assertNotIn("Existing database", c)

    def test_volume_used_by_another_container(self):
        d = FakeDocker()
        d.boxes = [{"name": "other", "ports": [], "mounts": [{"type": "volume", "source": "ora-new-data", "target": "/opt/oracle/oradata"}]}]
        self.assertEqual(self.checks(spec(), d)["Volume already used"].status, "fail")

    def test_mapping_and_paths(self):
        self.assertEqual(self.checks(spec(extra_mounts=[("vol", "relative/path", False)]))["Folder mapping"].status, "fail")
        self.assertEqual(self.checks(spec(extra_mounts=[("vol", "/opt/oracle/oradata", False)]))["Folder mapping"].status, "fail")
        self.assertEqual(self.checks(spec(dump_folder="relative"))["Dump folder"].status, "fail")
        self.assertEqual(self.checks(spec(dump_folder="\\\\server\\share"))["Dump folder"].status, "fail")

    def test_new_folder_where_only_folders_may_be_created(self):
        """Like C:\\ for a normal user: creating files is refused, creating folders is allowed."""
        with mock.patch.object(Path, "write_text", side_effect=PermissionError):
            self.assertEqual(self.checks(spec(dump_folder=str(self.dir / "ថ្មី" / "dpdump")))["Dump folder"].status, "ok")
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError):
            self.assertEqual(self.checks(spec(dump_folder=str(self.dir / "x")))["Dump folder"].status, "fail")
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_resources_and_password(self):
        self.assertEqual(self.checks(spec(memory=GB))["Memory limit"].status, "fail")
        self.assertEqual(self.checks(spec(memory=64 * GB))["Memory limit"].status, "fail")
        self.assertEqual(self.checks(spec(cpus=99))["CPU limit"].status, "fail")
        for pwd in ("", "short", 'has"quote99', "has$dollar99"):
            self.assertEqual(self.checks(spec(password=pwd))["Password"].status, "fail", pwd)


class TestProvision(Temp):
    def job(self, docker, s, **patches):
        jm = JobManager(Store(self.dir / "j.db"))
        self.addCleanup(jm.store.close)
        job = jm.submit("create", "container", lambda j: provision.provision(j, docker, s))
        wait(job)
        return job

    def test_failed_checks_create_nothing(self):
        d = FakeDocker()
        d.known_images = []
        job = self.job(d, spec())
        self.assertEqual(job.state, FAILED)
        self.assertNotIn("create", [c[0] for c in d.calls])

    def test_success_sets_password_privately(self):
        d, streams = FakeDocker(), []

        def stream(args, on_line, stop=None, env=None):
            streams.append((args, env))
            on_line("ORACLE PASSWORD FOR SYS, SYSTEM AND PDBADMIN: genPwd1_abc" if args[0] == "logs" else "id")
            return 0
        sent = []
        d.stream, d.sysdba = stream, lambda name, sql, timeout=60: (sent.append(sql), (0, "PASSWORDS_SET"))[1]
        state = {"open": True, "pdbs": {"ORCLPDB1": "READ WRITE"}}
        info = {"name": "ORCLCDB", "version": "12.2.0.1.0", "open_mode": "READ WRITE", "charset": "AL32UTF8"}
        with mock.patch.object(provision, "preflight", return_value=[]), mock.patch.object(provision, "_wait_open", return_value=state), \
                mock.patch.object(provision, "_wait_login", return_value=info):
            job = self.job(d, spec())
        self.assertEqual(job.state, COMPLETED, job.error)
        self.assertEqual(streams[0][0][0], "create")
        self.assertIn(SECRET, sent[0])
        log = "\n".join(job.lines) + json.dumps(d.calls) + str(streams)
        self.assertNotIn(SECRET, log)
        self.assertNotIn("genPwd1_abc", "\n".join(job.lines))
        self.assertNotIn("rm", [c[0] for c in d.calls])
        self.assertEqual(job.result["readiness"], provision.READY)
        self.assertTrue(all(job.meta["stages"].values()))

    def follow(self, s, state=None, login=None, boxes="running"):
        d = FakeDocker()
        d.stream = lambda args, on_line, stop=None, env=None: 0
        d.sysdba = lambda name, sql, timeout=60: (0, "PASSWORDS_SET")
        jm = JobManager(Store(self.dir / "f.db"))
        self.addCleanup(jm.store.close)
        state = state or {"pdbs": {"ORCLPDB1": "READ WRITE"}, "charset": "AL32UTF8"}
        with mock.patch.object(provision, "_wait_open", return_value=state), mock.patch.object(provision, "_wait_login", **(login or {"return_value": None})):
            job = jm.submit("follow", "container", lambda j: provision.follow_up(j, d, s, lambda p: "Saved"))
            wait(job)
        self.assertEqual([c for c in d.calls if c[0] in ("create", "rm")], [])
        return job

    def test_untested_login_is_not_called_ready(self):
        job = self.follow(spec(password="", reuse_database=True))
        self.assertEqual((job.state, job.result["readiness"], job.meta["stages"]["login"]), (WARNINGS, provision.UNVERIFIED, False))
        self.assertNotIn("Database ready", job.operation)

    def test_failed_login_keeps_the_connection_for_correction(self):
        job = self.follow(spec(reuse_database=True), login={"side_effect": JobFailed("ORA-01017")})
        self.assertEqual((job.state, job.meta["profile_name"]), (FAILED, "Saved"))
        self.assertTrue(job.meta["stages"]["open"] and not job.meta["stages"]["login"])

    def test_wrong_character_set_is_reported(self):
        job = self.follow(spec(password="", charset="AL32UTF8"), {"pdbs": {}, "charset": "WE8MSWIN1252"})
        self.assertIn("WE8MSWIN1252", "\n".join(job.lines))


class TestDockerActions(unittest.TestCase):
    def test_remove_never_forces_or_takes_volumes(self):
        d = FakeDocker()
        d.remove_container("ora")
        self.assertEqual(d.calls, [["container", "rm", "ora"]])

    def test_option_injection(self):
        d = FakeDocker()
        for fn in (lambda: d.remove_container("--force"), lambda: d.container_action("rm", "x"), lambda: d.remove_volume("-f"), lambda: d.pull("--all", print)):
            with self.assertRaises((ValueError, DockerError)):
                fn()
        self.assertEqual(d.calls, [])

    def test_failure_becomes_an_error(self):
        with self.assertRaises(DockerError):
            FakeDocker([(["volume", "rm"], 1, "volume is in use")]).remove_volume("x")


class TestSecrets(Temp):
    def test_masking(self):
        for t in (f"sqlplus system/{SECRET}@ORCL", f'ALTER USER X IDENTIFIED BY "{SECRET}"', f"ORACLE_PWD={SECRET}", f"password: {SECRET}"):
            self.assertNotIn(SECRET, mask_password(t, SECRET), t)
        self.assertNotIn("abcDEF1", mask_password("ORACLE PASSWORD FOR SYS, SYSTEM AND PDBADMIN: abcDEF1"))

    def test_logger_and_file(self):
        logger.register_secret("An0ther_Hidden")
        logger.info("value An0ther_Hidden here")
        self.assertNotIn("An0ther_Hidden", logger.get_full_text())
        for f in Path(logger.get_log_dir()).glob("*"):
            self.assertNotIn("An0ther_Hidden", f.read_text(encoding="utf-8", errors="replace"))

    def test_config_file_has_no_password(self):
        store = MemoryStore()
        c = SecureConfigManager(self.dir / "config.json", store)
        c.save_profile("A", {"container": "x", "service": "ORCL", "username": "system", "password": SECRET, "port": 1521})
        self.assertNotIn(SECRET, (self.dir / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(store.get("A"), SECRET)
        self.assertEqual(SecureConfigManager(self.dir / "config.json", store).get_profile("A")["password"], SECRET)
        c.delete_profile("A")
        self.assertIsNone(store.get("A"))

    def test_migration_from_version_1(self):
        old = self.dir / "old" / "config.json"
        old.parent.mkdir()
        text = json.dumps({"active_profile": "Main", "profiles": {"Main": {"container": "oracle12c", "service": "ORCL", "username": "system", "password": SECRET, "port": 1521,
                                                                       "windows_dump_path": "C:\\Oracle12cData\\dpdump"}}})
        old.write_text(text, encoding="utf-8")
        store = MemoryStore()
        c = SecureConfigManager(self.dir / "new.json", store, old)
        self.assertEqual((c.get_active_profile_name(), c.get_active_profile()["password"]), ("Main", SECRET))
        self.assertEqual(c.get_active_profile()["windows_dump_path"], "C:\\Oracle12cData\\dpdump")
        self.assertEqual(old.read_text(encoding="utf-8"), text)          # never modified
        self.assertNotIn(SECRET, (self.dir / "new.json").read_text(encoding="utf-8"))

    def test_broken_config(self):
        (self.dir / "config.json").write_text("{broken", encoding="utf-8")
        self.assertTrue(SecureConfigManager(self.dir / "config.json", MemoryStore()).get_all_profiles())

    def test_datapump_password_uses_stdin(self):
        d, seen = DockerManager("docker"), {}

        class P:
            def __init__(self, cmd, **kw):
                seen["cmd"] = cmd
                self.stdin, self.stdout, self.returncode = mock.MagicMock(), io.StringIO(""), 0
                self.stdin.write.side_effect = lambda x: seen.setdefault("stdin", x)

            def wait(self, *a):
                return 0

            def poll(self):
                return 0
        with mock.patch("app.docker_manager.subprocess.Popen", P):
            d.run_datapump("ora", "expdp", {"username": "system", "password": SECRET, "service": "ORCL"}, ["FULL=YES"])
        self.assertNotIn(SECRET, " ".join(seen["cmd"]))
        self.assertIn(SECRET, str(seen["stdin"]))
        with self.assertRaises(ValueError):
            d.run_datapump("ora", "rm", {}, [])
        with self.assertRaises(ValueError):
            d.run_datapump("ora", "expdp", {"username": "s", "password": "p", "service": "x"}, ["FULL=YES\nUSERID=other"])

    def test_generated_password(self):
        for _ in range(50):
            p = validate.oracle_password(validate.generate_password())
            self.assertRegex(p, r"^[A-Za-z][A-Za-z0-9_]{15}$")


class TestOracleConnection(unittest.TestCase):
    P = {"host": "db", "port": 1521, "service": "ORCL", "username": "scott", "password": "wrong"}

    def setUp(self):
        ora._refused.clear(), ora._accepted.clear()

    def test_dsn(self):
        self.assertIn("SERVICE_NAME=ORCL", ora.dsn(self.P))
        self.assertIn("SID=ORCL", ora.dsn({**self.P, "connect_by": "SID"}))

    def test_refused_password_is_not_repeated(self):
        import oracledb
        with mock.patch.object(ora.oracledb, "connect", side_effect=oracledb.DatabaseError("ORA-01017: invalid username/password")) as c:
            for _ in range(5):
                with self.assertRaises(ora.OracleError):
                    ora.connect(self.P)
            self.assertEqual(c.call_count, 1)                 # the account cannot be locked by a refreshing page
            with self.assertRaises(ora.OracleError):
                ora.connect({**self.P, "password": "new"})    # a corrected password is tried
            self.assertEqual(c.call_count, 2)
            with self.assertRaises(ora.OracleError):
                ora.test(self.P)                              # an explicit test is always allowed
            self.assertEqual(c.call_count, 3)

    def test_other_errors_are_retried(self):
        import oracledb
        with mock.patch.object(ora.oracledb, "connect", side_effect=oracledb.OperationalError("DPY-6005: cannot connect")) as c:
            for _ in range(2):
                with self.assertRaises(ora.OracleError):
                    ora.connect(self.P)
            self.assertEqual(c.call_count, 2)

    def test_no_password_sends_nothing(self):
        with mock.patch.object(ora.oracledb, "connect") as c, self.assertRaises(ora.OracleError):
            ora.connect({**self.P, "password": ""})
        c.assert_not_called()

    def test_charset_report(self):
        good = str(ora.charset_report({"charset": "AL32UTF8"}))
        bad = str(ora.charset_report({"charset": "WE8MSWIN1252"}))
        self.assertNotIn("cannot store Khmer", good)
        self.assertIn("cannot store Khmer", bad)
        self.assertIn("Never change the character set", bad)


class TestSqlSafety(unittest.TestCase):
    def test_classification_ignores_comments_and_text(self):
        for sql, kind in (("/* drop */ select 'delete' from dual", "query"), ("with x as (select 1 a from dual) select * from x", "query"), ("lock table t in share mode", "dml"),
                          ("call p()", "plsql"), ("-- x\ndrop table t", "ddl"), ("explain plan for select 1 from dual", "other")):
            self.assertEqual(ora.classify(sql), kind, sql)

    def test_read_only_refuses_what_can_change_data(self):
        for sql in ("delete from t", "select * from t for update", "with function f return number is begin return 1; end; select f from dual", "begin null; end;", "alter session set x=1", "set transaction read write"):
            self.assertTrue(ora.read_only_problem(sql), sql)
        for sql in ("select 'for update' from dual", "with a as (select 1 x from dual) select x from a", "rollback"):
            self.assertEqual(ora.read_only_problem(sql), "", sql)

    def test_danger(self):
        for sql in ("update t set a='where'", "update t set a=(select 1 from b where x=1)", "delete t -- where", "begin execute immediate 'drop table t'; end;", "begin commit; end;", "alter pluggable database x close"):
            self.assertTrue(ora.danger(sql), sql)
        for sql in ("update t set a=1 where b=2", "delete from t where a=q'[x]'", "begin null; end;", "select 1 from dual"):
            self.assertEqual(ora.danger(sql), "", sql)

    def test_new_passwords_are_hidden_in_history(self):
        for sql in ('create user a identified by "x y" account unlock', "alter user a identified by newpw1 replace oldpw1"):
            out = ora.safe_sql(sql)
            for word in ("x y", "newpw1", "oldpw1"):
                self.assertNotIn(word, out)
        self.assertEqual(ora.safe_sql("select replace(a, b) from t"), "select replace(a, b) from t")

    def test_restore_message_counts_only_real_errors(self):
        """The program creates the target user itself, so Oracle's note about it is no error."""
        d, o, c = FakeDocker(), mock.MagicMock(), mock.MagicMock()
        d.check_docker_engine, d.check_container_status = lambda: (True, ""), lambda n: ("running", "")
        o.test_oracle_connection.return_value, o.ensure_oracle_directory.return_value, o.ensure_user_exists.return_value = (True, {}, ""), (True, ""), (True, "")
        note = 'ORA-31684: Object type USER:"B" already exists\n'
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "A.DMP").write_bytes(b"x")
            prof = {"container": "c", "windows_dump_path": folder, "password": "x"}
            for text, words in ((note, "finished successfully"), (note + 'ORA-39151: Table "B"."T" exists\n', "with 1 error message")):
                d.resolve_profile_paths = lambda q, strict=False: (True, {**prof, "container_dump_path": "/d"}, "")
                d.run_datapump = lambda *a, **k: (5, text + 'Job "X" completed with 1 error(s)')
                ok, msg = RestoreManager(d, o, c).execute_restore(prof, "A.DMP", {"mode": "SCHEMA", "schemas": "A", "remap_schema": "A:B", "dump_schemas": ["A"]}, profile_name="p")
                self.assertTrue(ok, msg)
                self.assertIn(words, msg)

    def test_services_refuse_a_read_only_connection(self):
        prod = {"name": "P", "environment": "Production", "container": "c"}
        with mock.patch.object(ora, "connect") as c:
            with self.assertRaises(ora.OracleError):
                ora.execute_all(prod, ["DROP USER X"])
            c.assert_not_called()
        d = FakeDocker()
        self.assertFalse(RestoreManager(d, OracleManager(d), mock.MagicMock()).execute_restore(prod, "A.DMP", {})[0])
        self.assertFalse(OracleManager(d).drop_schema_cascade(prod, "HR")[0])
        self.assertEqual(d.calls, [])


class TestSql(unittest.TestCase):
    def test_split(self):
        text = "SELECT ';' FROM dual;\n-- a;b\nINSERT INTO t VALUES (q'[it's; ok]');\nBEGIN\n  NULL;\nEND;\n/\nSELECT 'ខ្មែរ' FROM dual"
        parts = [p[2] for p in ora.split_statements(text)]
        self.assertEqual(len(parts), 4)
        self.assertTrue(parts[2].rstrip().endswith("END;"))

    def test_classify_and_danger(self):
        self.assertEqual([ora.classify(s) for s in ("select 1 from dual", "/*x*/ WITH a AS (SELECT 1 FROM dual) SELECT * FROM a", "delete from t", "drop table t", "begin null; end;")],
                         ["query", "query", "dml", "ddl", "plsql"])
        self.assertTrue(ora.danger("DELETE FROM t"))
        self.assertFalse(ora.danger("DELETE FROM t WHERE id=1"))
        self.assertTrue(ora.danger("-- c\nDROP USER x"))

    def test_read_only(self):
        with mock.patch.object(ora, "connect", return_value=mock.MagicMock()):
            w = ora.Workspace({}, True)
        for s in ("DELETE FROM t", "DROP TABLE t", "BEGIN x; END;"):
            with self.assertRaises(ora.OracleError):
                w.execute(s)
        w.con.cursor.assert_not_called()

    def test_statements_are_validated(self):
        for fn in (lambda: ora.sql_create_user("a b", "Passw0rd_1", "USERS", "TEMP", "100M", []), lambda: ora.sql_create_user("ab", 'x"y', "USERS", "TEMP", "100M", []),
                   lambda: ora.sql_create_user("ab", "Passw0rd_1", "USERS", "TEMP", "100M; DROP USER x", []), lambda: ora.privilege("CONNECT TO x; DROP"),
                   lambda: ora.sql_create_tablespace("ts", "/x'.dbf", "10M"), lambda: ora.sql_resize_datafile("/x.dbf", "10M; x")):
            with self.assertRaises(ValueError):
                fn()
        self.assertNotIn("DBA", " ".join(ora.sql_create_user("ab", "Passw0rd_1", "USERS", "TEMP", "100M", ["CREATE SESSION"])))


class TestBackupRestore(Temp):
    def rm(self):
        return RestoreManager(FakeDocker(), mock.MagicMock(), mock.MagicMock())

    def test_expdp(self):
        p = BackupManager.build_expdp_params("A.DMP", "A.LOG", "SCHEMA", "hr, sales", "", {"consistent": True})
        self.assertIn("SCHEMAS=HR,SALES", p)
        self.assertIn("FLASHBACK_TIME=SYSTIMESTAMP", p)
        p = BackupManager.build_expdp_params("A.DMP", "A.LOG", "TABLES", "hr.emp", "", {"filesize": "2G"})
        self.assertIn("DUMPFILE=A_%U.DMP", p)
        self.assertIn("TABLES=HR.EMP", p)

    def test_expdp_injection(self):
        for t in ("x; touch /tmp/a", "a' ", "$(id)", "a\nFULL=YES"):
            with self.assertRaises(ValueError, msg=t):
                BackupManager.build_expdp_params("A.DMP", "A.LOG", "SCHEMA", t)
        with self.assertRaises(ValueError):
            BackupManager.build_expdp_params("../A.DMP", "A.LOG")
        with self.assertRaises(ValueError):
            BackupManager.build_expdp_params("A.DMP", "A.LOG", "SCHEMA", "")

    def test_impdp(self):
        p = self.rm().build_impdp_params("A.DMP", "A.LOG", {"mode": "SCHEMA", "schemas": "hr", "remap_schema_old": "hr", "remap_schema_new": "hr2", "table_exists_action": "SKIP"})
        for want in ("SCHEMAS=HR", "REMAP_SCHEMA=HR:HR2", "TABLE_EXISTS_ACTION=SKIP"):
            self.assertIn(want, p)
        for bad in ({"table_exists_action": "DROP"}, {"mode": "TABLES"}, {"content": "X"}, {"remap_datafile": "a:b"}, {"include": "A\nUSERID=x"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.rm().build_impdp_params("A.DMP", "A.LOG", bad)
        with self.assertRaises(ValueError):
            self.rm().build_impdp_params("my file.dmp", "A.LOG")

    def test_extracting_keeps_an_existing_dump(self):
        (self.dir / "X.DMP").write_bytes(b"precious")
        with gzip.open(self.dir / "X.DMP.gz", "wb") as f:
            f.write(b"other")
        name, extracted = RestoreManager.decompress_if_needed(self.dir, "X.DMP.gz")
        self.assertTrue(extracted)
        self.assertNotEqual(name, "X.DMP")
        self.assertEqual((self.dir / "X.DMP").read_bytes(), b"precious")

    def test_zip_cannot_escape(self):
        with zipfile.ZipFile(self.dir / "a.zip", "w") as z:
            z.writestr("../../evil.dmp", b"x")
        name, _ = RestoreManager.decompress_if_needed(self.dir, "a.zip")
        self.assertTrue((self.dir / name).exists())
        self.assertFalse((self.dir.parent.parent / "evil.dmp").exists())

    def test_new_user_has_no_dba_and_no_known_password(self):
        o, sent = OracleManager(DockerManager()), []
        with mock.patch.object(o, "user_exists", return_value=False), mock.patch.object(o, "run_sqlplus_command", side_effect=lambda p, sql, *a, **k: (sent.append(sql), (0, "", ""))[1]):
            ok, msg = o.ensure_user_exists({}, "new_app")
        self.assertTrue(ok)
        self.assertNotIn("DBA", sent[0])
        self.assertNotIn('"123"', sent[0])
        self.assertIn("random password", msg)

    def test_connect_string_refuses_quotes(self):
        with self.assertRaises(ValueError):
            connect_string({"username": "system", "password": 'a"b', "service": "ORCL"})


def wait(job, seconds=8):
    end = time.time() + seconds
    while (job.active or job.ended is None) and time.time() < end:
        time.sleep(0.01)
    time.sleep(0.05)


class TestJobs(Temp):
    def setUp(self):
        super().setUp()
        self.store = Store(self.dir / "s.db")
        self.addCleanup(self.store.close)
        self.jm = JobManager(self.store, 1)

    def run_job(self, fn):
        j = self.jm.submit("n", "k", fn)
        wait(j)
        return j

    def test_states(self):
        self.assertEqual(self.run_job(lambda j: j.log("x")).state, COMPLETED)
        self.assertEqual(self.run_job(lambda j: j.warn("x")).state, WARNINGS)

        def fail(j):
            raise JobFailed("reason")
        j = self.run_job(fail)
        self.assertEqual((j.state, j.error), (FAILED, "reason"))
        self.assertEqual(self.run_job(lambda j: 1 / 0).state, FAILED)
        self.assertEqual(len(self.store.jobs()), 4)

    def test_cancel(self):
        def work(j):
            while True:
                j.check_cancel()
                time.sleep(0.01)
        j = self.jm.submit("n", "k", work)
        time.sleep(0.05)
        self.jm.cancel(j.id)
        wait(j)
        self.assertEqual(j.state, CANCELLED)

    def test_heavy_jobs_wait(self):
        gate, order = threading.Event(), []
        a = self.jm.submit("a", "k", lambda j: (order.append("a"), gate.wait(5)))
        time.sleep(0.1)
        b = self.jm.submit("b", "k", lambda j: order.append("b"))
        time.sleep(0.1)
        self.assertEqual(order, ["a"])
        gate.set()
        wait(a), wait(b)
        self.assertEqual(order, ["a", "b"])

    def test_interrupted_after_a_crash(self):
        self.store.save_job({"id": "dead", "name": "n", "kind": "k", "state": "Running", "operation": "", "started": 1, "ended": None, "progress": None, "error": "", "log": "", "pid": 0, "meta": "{}"})
        self.assertEqual(JobManager(self.store).reconcile(), 1)
        self.assertEqual(self.store.jobs()[0]["state"], INTERRUPTED)


class TestScheduler(Temp):
    def test_command(self):
        s = scheduler.new_schedule(profile="A", frequency="WEEKLY", days=["MON", "FRI"], time="21:30")
        x = scheduler.task_xml({**s, "every": 2, "name": "a <b> & c", "start": "2027-01-04"})
        import xml.etree.ElementTree as ET
        ET.fromstring(x.split("?>", 1)[1])   # valid XML whatever the name is
        for part in ("<Monday /><Friday />", "<WeeksInterval>2<", "2027-01-04T21:30:00", f"--run-schedule {s['id']}", "IgnoreNew", "a &lt;b&gt; &amp; c"):
            self.assertIn(part, x)
        self.assertIn("<Enabled>false</Enabled></Settings>", scheduler.task_xml({**s, "enabled": False}))
        for bad in ({"time": "25:00"}, {"id": "x & calc"}, {"backup_type": "SCHEMA", "target": ""}, {"keep": -1}, {"frequency": "WEEKLY", "days": []}, {"start": "31/01/2027"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                scheduler.task_xml({**s, **bad})

    def test_next_run(self):
        now = datetime.datetime(2026, 12, 26, 23, 0)
        s = scheduler.new_schedule(profile="A", time="22:00", start="2026-12-01")
        self.assertEqual(scheduler.next_run(s, now), datetime.datetime(2026, 12, 27, 22, 0))
        s.update(frequency="MONTHLY", day_of_month=5)
        self.assertEqual(scheduler.next_run(s, now), datetime.datetime(2027, 1, 5, 22, 0))

    def test_next_run_with_intervals(self):
        at = lambda *a: datetime.datetime(*a, 22, 0)
        run = lambda now, **k: scheduler.next_run(scheduler.new_schedule(profile="A", time="22:00", **k), now)
        self.assertEqual(run(datetime.datetime(2026, 12, 26, 23, 0), start="2026-12-24", every=3), at(2026, 12, 27))
        self.assertEqual(run(datetime.datetime(2026, 12, 27, 23, 0), start="2026-12-24", every=3), at(2026, 12, 30))
        self.assertEqual(run(datetime.datetime(2026, 12, 1, 9, 0), start="2027-02-10", every=5), at(2027, 2, 10))   # not before the start date
        week = dict(frequency="WEEKLY", days=["MON", "FRI"], every=2, start="2026-12-21")   # weeks of 20 Dec, 3 Jan, ...
        self.assertEqual(run(datetime.datetime(2026, 12, 22), **week), at(2026, 12, 25))
        self.assertEqual(run(datetime.datetime(2026, 12, 26), **week), at(2027, 1, 4))
        self.assertIsNone(run(datetime.datetime(2026, 12, 26), enabled=False))

    def test_task_state(self):
        s = scheduler.new_schedule(profile="A")
        program = scheduler.launch_command(s["id"])[0]
        self.assertEqual(scheduler.task_state(s, None), "Missing")
        self.assertEqual(scheduler.task_state(s, {"program": program, "state": "Ready"}), "ok")
        self.assertEqual(scheduler.task_state(s, {"program": "C:\\gone\\TUFU.exe", "state": "Ready"}), "Program moved")
        self.assertEqual(scheduler.task_state({**s, "enabled": False}, {"program": program, "state": "Ready"}), "Differs")
        self.assertEqual(scheduler.task_state({**s, "enabled": False}, {"program": program, "state": "Disabled"}), "off")

    def test_only_one_run_at_a_time(self):
        with scheduler.only_one("0000beef"):
            import subprocess, sys
            code = "import sys; sys.path[:0]=['.']\nfrom app.services import scheduler\ntry:\n  scheduler.only_one('0000beef').__enter__(); print('started')\nexcept Exception as e: print('refused')"
            out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parents[1]).stdout
            self.assertEqual(out.strip(), "refused")   # another process
        with scheduler.only_one("0000beef"):
            pass   # free again

    def test_retention_touches_only_its_own_files(self):
        s = scheduler.new_schedule(profile="A", keep=2)
        p = scheduler.prefix(s)
        for d in (1, 2, 3, 4):
            for ext in ("DMP.gz", "LOG"):
                (self.dir / f"{p}_2026120{d}_220000.{ext}").write_text("x")
        others = [f"{p}_notes.DMP", "ORACLE_BACKUP_20260101_000000.DMP.gz", "SCHED_00000000_20260101_000000.DMP", f"{p}_20260101_000000.DMP.txt"]
        for n in others:
            (self.dir / n).write_text("x")
        self.assertEqual([f.name for f in scheduler.retention_candidates(s, str(self.dir))],
                         [f"{p}_2026120{d}_220000.{e}" for d in (1, 2) for e in ("DMP.gz", "LOG")])
        self.assertEqual(scheduler.retention_candidates({**s, "keep": 0}, str(self.dir)), [])

    def test_schedule_that_is_off_does_not_run_by_itself(self):
        store = Store(self.dir / "off.db")
        self.addCleanup(store.close)
        s = scheduler.new_schedule(profile="A", enabled=False, retries=0)
        store.save_schedule(s)
        ctx = mock.MagicMock(store=store)
        ctx.backup.return_value.execute_backup.return_value = (True, "msg", self.dir / "x.DMP")
        for manual, state in ((False, FAILED), (True, COMPLETED)):
            j = JobManager(store).submit("s", "k", lambda j: scheduler.run(j, ctx, s["id"], manual))
            wait(j)
            self.assertEqual(j.state, state)
        self.assertEqual(ctx.backup.return_value.execute_backup.call_count, 1)

    def test_damaged_backup_deletes_nothing(self):
        j, left, _ = self.run_it(True, b"not gzip", "DMP.gz")
        self.assertEqual((j.state, left), (WARNINGS, 2))

    def run_it(self, ok, content=b"dump", ext="DMP"):
        s = scheduler.new_schedule(profile="A", keep=1, retries=0)
        for d in (1, 2):
            (self.dir / f"{scheduler.prefix(s)}_2026120{d}_220000.DMP").write_text("x")
        store = Store(self.dir / "s.db")
        self.addCleanup(store.close)
        store.save_schedule(s)
        ctx = mock.MagicMock(store=store)
        new = self.dir / f"{scheduler.prefix(s)}_20261203_220000.{ext}"
        ctx.backup.return_value.execute_backup.side_effect = lambda *a, **k: (ok and new.write_bytes(content), (ok, "msg", new))[1]
        j = JobManager(store).submit("s", "k", lambda j: scheduler.run(j, ctx, s["id"]))
        wait(j)
        return j, len(list(self.dir.glob("SCHED_*.DMP"))), store.schedule(s["id"])

    def test_failed_backup_deletes_nothing(self):
        j, left, s = self.run_it(False)
        self.assertEqual((j.state, left), (FAILED, 2))
        self.assertIn("Failed", s["last_result"])

    def test_good_backup_applies_retention(self):
        j, left, s = self.run_it(True)
        self.assertEqual((j.state, left, s["last_result"]), (COMPLETED, 1, "Completed"))


class TestFilesAndReports(Temp):
    def test_copy_never_overwrites(self):
        a, b = self.dir / "ក ខ", self.dir / "to"
        a.mkdir(), b.mkdir()
        (a / "x.dmp").write_bytes(b"new")
        (b / "x.dmp").write_bytes(b"old")
        with self.assertRaises((OSError, ValueError)):
            dumpfiles.copy(str(a / "x.dmp"), str(b))
        self.assertEqual((b / "x.dmp").read_bytes(), b"old")
        (b / "x.dmp").unlink()
        dumpfiles.copy(str(a / "x.dmp"), str(b), move=True)
        self.assertEqual((b / "x.dmp").read_bytes(), b"new")
        self.assertFalse((a / "x.dmp").exists())

    def test_rename_and_scan(self):
        (self.dir / "a.dmp").write_text("x")
        with self.assertRaises(ValueError):
            dumpfiles.rename(str(self.dir / "a.dmp"), "../b.dmp")
        dumpfiles.rename(str(self.dir / "a.dmp"), "b.dmp")
        self.assertEqual([r["name"] for r in dumpfiles.scan({str(self.dir): "P", "Z:\\missing": ""})], ["b.dmp"])

    def test_export(self):
        export.to_csv(str(self.dir / "a.csv"), ["ឈ្មោះ"], [["=1+1"], ["សួស្តី"]])
        text = (self.dir / "a.csv").read_text(encoding="utf-8-sig")
        self.assertIn("សួស្តី", text)
        export.to_xlsx(str(self.dir / "a.xlsx"), ["ឈ្មោះ", "n"], [["សួស្តី <&>", 5], [None, 1.5]])
        with zipfile.ZipFile(self.dir / "a.xlsx") as z:
            self.assertIsNone(z.testzip())
            self.assertIn("សួស្តី &lt;&amp;&gt;", "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xml")))

    def test_diagnostics(self):
        codes = [e.code for e in diagnostics.explain("ORA-12514: TNS:listener does not currently know of service")]
        self.assertIn("ORA-12514", codes)
        self.assertEqual(diagnostics.explain("all good"), [])
        self.assertIn("ORA-99999", diagnostics.unknown_codes("ORA-99999: x"))

    def test_migration_compare(self):
        a = {"objects": {"TABLE": 2, "VIEW": 1}, "tables": {"A": 5, "B": 0}, "invalid": []}
        self.assertEqual(migration.compare(a, a), [])
        out = "\n".join(migration.compare(a, {"objects": {"TABLE": 1, "VIEW": 1}, "tables": {"A": 4}, "invalid": ["V"]}))
        for want in ("Table A", "Table B", "invalid", "TABLE: 2"):
            self.assertIn(want, out)


if __name__ == "__main__":
    unittest.main()
