"""Restore to another server: options, unpacking and clean-up. The server itself is tested by integration_live.py."""

import helpers  # first: isolates settings and credentials
import gzip
import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import oracledb

from app.core.jobs import Job, JobFailed
from app.services import remote_backup as rb
from app.services import remote_restore as rr


class TestPlan(unittest.TestCase):
    def test_defaults_are_safe(self):
        p = rr.plan({})
        self.assertEqual((p["mode"], p["parameters"], p["filters"]), ("FULL", [("TABLE_EXISTS_ACTION", "SKIP")], []))

    def test_schema_and_rename(self):
        p = rr.plan({"mode": "SCHEMA", "schemas": "hr, sales", "remap_schema_old": "hr", "remap_schema_new": "hr2"})
        self.assertEqual(p["filters"], [("SCHEMA_EXPR", "IN ('HR','SALES')")])
        self.assertEqual(p["remaps"], [("REMAP_SCHEMA", "HR", "HR2")])

    def test_tables(self):
        p = rr.plan({"mode": "TABLES", "tables": "emp, dept"}, "hr")
        self.assertEqual((p["mode"], p["schemas"]), ("TABLE", ["HR"]))
        self.assertIn(("NAME_EXPR", "IN ('EMP','DEPT')"), p["filters"])

    def test_refused(self):
        for o in ({"drop_schema_before_restore": True}, {"mode": "SCHEMA", "schemas": "x' OR 1=1"}, {"mode": "SCHEMA"}, {"mode": "TABLES", "tables": "a.t, b.t"},
                  {"remap_schema_old": "hr", "remap_schema_new": "sys"}, {"include": "TABLE:\"IN ('A')\""}, {"include": "TABLE", "exclude": "VIEW"},
                  {"remap_datafile": "'a':'b'"}, {"disable_constraints": True}, {"table_exists_action": "DROP"}):
            with self.subTest(o), self.assertRaises(ValueError):
                rr.plan(o)


class TestFiles(unittest.TestCase):
    def test_archives_are_unpacked_while_reading(self):
        with tempfile.TemporaryDirectory() as d:
            data, base = b"dump" * 1000, Path(d)
            (base / "a.dmp").write_bytes(data)
            (base / "a.dmp.gz").write_bytes(gzip.compress(data))
            with zipfile.ZipFile(base / "a.zip", "w") as z:
                z.writestr("folder/a.DMP", data)
            for n in ("a.dmp", "a.dmp.gz", "a.zip"):
                with self.subTest(n), rr.open_dump(str(base / n)) as (f, percent):
                    self.assertEqual(f.read(), data)
                    self.assertAlmostEqual(percent(), 100, delta=1)

    def test_upload_never_overwrites(self):
        with mock.patch.object(rr, "remote_size", return_value=5), mock.patch.object(rr, "write_block") as w, self.assertRaises(JobFailed):
            rr.upload(Job("x", "restore"), mock.Mock(), "D", "none.dmp", "A.DMP")
        w.assert_not_called()

    def test_schemas_across_blocks(self):
        text = b'xx CREATE USER "HR" IDENTIFIED; CREATE TABLE "OTHER"."T" CREATE USER "SYSTEM"'
        self.assertEqual(rr.schemas_in_ddl([text[:12], text[12:]]), ["HR"])
        self.assertEqual(rr.schemas_in_ddl([b'CREATE TABLE "OWN"."T"']), ["OWN"])

    def test_oracle_reason_without_code_lines(self):
        import oracledb
        s = mock.MagicMock()
        s.con.cursor.return_value.__enter__.return_value.var.return_value.getvalue.return_value = 7
        s.run.side_effect = [oracledb.DatabaseError("ORA-39001: invalid argument value\nORA-06512: at line 1"), None]
        plan = {**rr.plan({}), "filters": []}
        with mock.patch.object(rr, "_status", return_value=("", "ORA-39001: invalid argument value\nORA-31619: invalid dump file", None)), self.assertRaises(JobFailed) as e:
            rr.run_pump(Job("x", "restore"), s, "IMPORT", plan, "D", ["A.DMP"], "A.LOG")
        self.assertEqual(str(e.exception), "ORA-39001: invalid argument value\nORA-31619: invalid dump file")
        self.assertIn("STOP_JOB", s.run.call_args[0][0])


class Server:
    """A file on the 'server', behind a network that fails on request."""
    def __init__(self, lose=()):
        self.data, self.calls, self.lose = None, 0, dict(lose)

    def write(self, s, directory, name, block, first):
        self.calls += 1
        keep = self.lose.pop(self.calls, None)
        self.data = (b"" if first else self.data or b"") + (block if keep is None else block[:keep])
        if keep is not None:
            raise oracledb.OperationalError("DPY-4011: the database or network closed the connection")

    def size(self, *_):
        return None if self.data is None else len(self.data)


class TestNetwork(unittest.TestCase):
    def send(self, lose, connect=None):
        srv, job, data = Server(lose), Job("x", "restore"), bytes(range(256)) * 40
        job.stop_event.wait = lambda t=None: False
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rr, "CHUNK", 1000), mock.patch.object(rr, "write_block", srv.write), \
                mock.patch.object(rr, "remote_size", srv.size), mock.patch.object(rr.ora, "connect", side_effect=connect or (lambda p: mock.MagicMock())) as c:
            (Path(d) / "a.dmp").write_bytes(data)
            rr.upload(job, mock.MagicMock(), "D", str(Path(d) / "a.dmp"), "A.DMP", {"host": "far"})
        self.assertEqual(srv.data, data)
        return c

    def test_upload_continues_after_a_cut(self):
        for lose in ({1: 0}, {3: 0}, {3: 1000}, {3: 417}, {11: 5}, {2: 10, 3: 20, 4: 0}):
            with self.subTest(lose):
                self.assertEqual(self.send(lose).call_count, len(lose))

    def test_gives_up_with_the_original_error(self):
        with self.assertRaises(oracledb.Error) as e:
            self.send({2: 0}, rr.ora.OracleError("DPY-6005: cannot connect"))
        self.assertIn("DPY-4011", str(e.exception))

    def test_refused_password_is_not_repeated(self):
        connect = mock.Mock(side_effect=rr.ora.OracleError("ORA-01017: invalid username/password"))
        with mock.patch.object(rr.ora, "connect", connect), self.assertRaises(rr.ora.OracleError):
            job = Job("x", "restore")
            job.stop_event.wait = lambda t=None: False
            rr.reconnect(job, mock.MagicMock(), {"host": "far"}, oracledb.OperationalError("DPY-4011: closed"))
        connect.assert_called_once()

    def test_unencrypted_dump_needs_consent(self):
        s, job = mock.Mock(), Job("x", "restore")
        with mock.patch.object(rr.ora, "encrypted", return_value=False):
            with self.assertRaises(JobFailed):
                rr.check_private(job, s, {"host": "db.example"}, False)
            rr.check_private(job, s, {"host": "localhost"}, False)
            rr.check_private(job, s, {"host": "db.example"}, True)
        self.assertTrue(job.warnings)

    def test_tls(self):
        p = {"host": "h", "port": 2484, "service": "X", "protocol": "TCPS", "wallet": "C:\\w"}
        self.assertIn("(PROTOCOL=TCPS)", rr.ora.dsn(p))
        self.assertEqual(rr.ora._tls(p), {"ssl_server_dn_match": True, "wallet_location": "C:\\w"})
        self.assertIn("(PROTOCOL=TCP)", rr.ora.dsn({**p, "protocol": ""}))
        self.assertNotEqual(rr.ora.identity(p), rr.ora.identity({**p, "protocol": ""}))


class TestReading(unittest.TestCase):
    def test_every_block_is_read_and_a_cut_is_repaired(self):
        """FSEEK of UTL_FILE failed after the first block (found by the live test), so it must not come back."""
        self.assertNotIn("FSEEK", rr._READ)
        data, asked = bytes(range(256)) * 30, []

        def execute(sql, dir, name, pos, amount, data):
            asked.append(pos)
            if len(asked) == 2:
                raise oracledb.OperationalError("DPY-4011: closed")
        s = mock.MagicMock()
        cur = s.con.cursor.return_value.__enter__.return_value
        cur.execute.side_effect = execute
        cur.var.return_value.getvalue.side_effect = lambda: mock.Mock(read=lambda: data[asked[-1]:asked[-1] + 1000])
        with mock.patch.object(rr, "CHUNK", 1000), mock.patch.object(rr, "remote_size", return_value=len(data)), mock.patch.object(rr, "reconnect") as again:
            self.assertEqual(b"".join(rr.read_blocks(s, "D", "A", Job("x", "backup"), {"host": "h"})), data)
        again.assert_called_once()
        self.assertEqual(asked[:4], [0, 1000, 1000, 2000])


class TestBackup(unittest.TestCase):
    def test_plan(self):
        p = rb.plan({"mode": "TABLES", "target": "hr.emp, dept", "compression": "GZIP", "consistent": True, "exclude": "statistics"}, "hr")
        self.assertEqual((p["mode"], p["schemas"], p["gzip"]), ("TABLE", ["HR"], True))
        self.assertIn(("EXCLUDE_PATH_EXPR", "IN ('STATISTICS')"), p["filters"])
        self.assertIn(("FLASHBACK_TIME", "SYSTIMESTAMP"), p["parameters"])
        for o in ({"mode": "SCHEMA"}, {"mode": "TABLES", "target": "a.b, c.d"}, {"parallel": 2}, {"compression": "ZIP"}, {"version": "1; DROP"}, {"mode": "SCHEMA", "target": "x' OR 1=1"}):
            with self.subTest(o), self.assertRaises(ValueError):
                rb.plan(o, "u")

    def fetch(self, blocks, size, packed=False, there=False):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rr, "remote_size", return_value=size), mock.patch.object(rr, "read_blocks", return_value=iter(blocks)):
            target = Path(d) / "a.DMP"
            if there:
                target.write_bytes(b"old")
            try:
                digest = rb.download(Job("x", "backup"), mock.Mock(), {}, "D", "A", target, packed)
                return digest, target.read_bytes(), os.listdir(d)
            except JobFailed as e:
                return str(e), target.read_bytes() if there else None, os.listdir(d)

    def test_download(self):
        data = b"abc" * 999
        for packed in (False, True):
            digest, saved, files = self.fetch([data[:1000], data[1000:]], len(data), packed)
            self.assertEqual((digest, gzip.decompress(saved) if packed else saved, files), (hashlib.sha256(data).hexdigest(), data, ["a.DMP"]))

    def test_incomplete_download_leaves_no_file(self):
        why, _, files = self.fetch([b"abc"], 10)
        self.assertIn("not complete", why)
        self.assertEqual(files, [])

    def test_existing_backup_is_kept(self):
        why, saved, files = self.fetch([b"abc"], 3, there=True)
        self.assertEqual((saved, files), (b"old", ["a.DMP"]))
        self.assertIn("already exists", why)

    def test_full_disk(self):
        with mock.patch.object(rb.shutil, "disk_usage", return_value=mock.Mock(free=5)):
            self.assertIn("Not enough space", self.fetch([b"abc"], 3)[0])


if __name__ == "__main__":
    unittest.main()
