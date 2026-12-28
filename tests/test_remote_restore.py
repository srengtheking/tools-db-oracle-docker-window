"""Restore to another server: options, unpacking and clean-up. The server itself is tested by integration_live.py."""

import helpers  # first: isolates settings and credentials
import gzip
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from app.core.jobs import Job, JobFailed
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


if __name__ == "__main__":
    unittest.main()
