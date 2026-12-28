"""
Comprehensive Unit Test Suite for Oracle Docker DB Tool.
Tests configuration persistence, profile switching, password scrubbing,
command generation, and file formatting without requiring a live Oracle instance.
"""

import helpers  # noqa: F401  (first: isolates settings and credentials)
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from app.utils import (
    mask_password,
    format_bytes,
    format_timestamp,
    generate_backup_filename,
    generate_restore_log_filename,
    sanitize_windows_path
)
from app.config_manager import ConfigManager
from app.profile_manager import ProfileManager
from app.docker_manager import DockerManager
from app.oracle_manager import OracleManager
from app.restore_manager import RestoreManager


class TestOracleDBToolCore(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_path = Path(self.temp_dir) / "test_config.json"
        self.config_mgr = ConfigManager(self.config_path)
        self.profile_mgr = ProfileManager(self.config_mgr)
        self.docker_mgr = DockerManager()
        self.oracle_mgr = OracleManager(self.docker_mgr)
        self.restore_mgr = RestoreManager(self.docker_mgr, self.oracle_mgr, self.config_mgr)

    def tearDown(self):
        try:
            shutil.rmtree(self.temp_dir)
        except Exception:
            pass

    def test_password_masking(self):
        # Test connection string masking
        raw_cmd = "sqlplus -s system/secret123@ORCL"
        masked = mask_password(raw_cmd)
        self.assertNotIn("secret123", masked)
        self.assertIn("system/********@ORCL", masked)

        # Test with explicit password
        explicit_masked = mask_password("Connecting with MyComplexPass!", "MyComplexPass!")
        self.assertEqual(explicit_masked, "Connecting with ********")

        # Test expdp command line
        exp_cmd = "expdp scott/tiger@orclpdb DIRECTORY=DPDUMP FULL=YES"
        self.assertIn("scott/********@orclpdb", mask_password(exp_cmd))

    def test_format_bytes(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1024), "1.00 KB")
        self.assertEqual(format_bytes(1048576), "1.00 MB")
        self.assertEqual(format_bytes(1073741824), "1.00 GB")
        self.assertEqual(format_bytes(2684354560), "2.50 GB")

    def test_backup_filename_generation(self):
        dmp_file, log_file = generate_backup_filename("TEST_DB")
        self.assertTrue(dmp_file.startswith("TEST_DB_"))
        self.assertTrue(dmp_file.endswith(".DMP"))
        self.assertTrue(log_file.startswith("TEST_DB_"))
        self.assertTrue(log_file.endswith(".LOG"))

    def test_restore_log_filename(self):
        log_name = generate_restore_log_filename("VBANX_DB_SHK8-6-26.DMP")
        self.assertTrue(log_name.startswith("RESTORE_VBANX_DB_SHK8_6_26_"))
        self.assertTrue(log_name.endswith(".LOG"))

    def test_config_lifecycle(self):
        self.assertTrue(self.config_path.exists())
        self.assertEqual(self.config_mgr.get_active_profile_name(), "Oracle 12c Local")

        prof = self.config_mgr.get_active_profile()
        self.assertEqual(prof["container"], "oracle12c")
        self.assertEqual(prof["service"], "ORCL")

    def test_profile_manager_crud(self):
        # Create new profile
        success, msg = self.profile_mgr.create_new_profile("Oracle 19c Prod")
        self.assertTrue(success)
        self.assertIn("Oracle 19c Prod", self.profile_mgr.get_profile_names())
        self.assertEqual(self.profile_mgr.get_active_profile_name(), "Oracle 19c Prod")

        # Save profile update
        update_data = {
            "container": "oracle19c_prod",
            "service": "ORCLPDB1",
            "username": "admin",
            "password": "strongPassword99",
            "port": 1521,
            "windows_dump_path": "E:\\Backups\\dpdump",
            "container_dump_path": "/opt/oracle/dpdump",
            "docker_path": "docker",
            "last_backup": "",
            "last_restore": ""
        }
        ok, save_msg = self.profile_mgr.save_profile("Oracle 19c Prod", update_data)
        self.assertTrue(ok)

        # Verify saved data
        p = self.profile_mgr.get_profile_data("Oracle 19c Prod")
        self.assertEqual(p["container"], "oracle19c_prod")
        self.assertEqual(p["service"], "ORCLPDB1")

        # Clone profile
        clone_ok, clone_msg = self.profile_mgr.clone_profile("Oracle 19c Prod", "Oracle 19c Staging")
        self.assertTrue(clone_ok)
        self.assertIn("Oracle 19c Staging", self.profile_mgr.get_profile_names())

        # Switch profile
        self.profile_mgr.switch_profile("Oracle 12c Local")
        self.assertEqual(self.profile_mgr.get_active_profile_name(), "Oracle 12c Local")

        # Delete profile
        del_ok, del_msg = self.profile_mgr.delete_profile("Oracle 19c Staging")
        self.assertTrue(del_ok)
        self.assertNotIn("Oracle 19c Staging", self.profile_mgr.get_profile_names())

    def test_dump_file_discovery(self):
        # Create dummy DMP files in temp dir
        dump_dir = Path(self.temp_dir) / "dpdump"
        dump_dir.mkdir()
        (dump_dir / "BACKUP_1.DMP").write_bytes(b"0" * 2048)
        (dump_dir / "BACKUP_2.dmp").write_bytes(b"0" * 4096)
        (dump_dir / "README.txt").write_text("not a dump")

        found = self.restore_mgr.list_available_dump_files(str(dump_dir))
        self.assertEqual(len(found), 2)
        filenames = [f["filename"] for f in found]
        self.assertIn("BACKUP_1.DMP", filenames)
        self.assertIn("BACKUP_2.dmp", filenames)
        self.assertNotIn("README.txt", filenames)

    def test_impdp_command_builder(self):
        profile = {
            "username": "system",
            "password": "123",
            "service": "ORCL"
        }
        options = {
            "mode": "SCHEMA",
            "schemas": "HR,SCOTT",
            "remap_schema": "hr : hr_new",
            "remap_tablespace": "tbs_data : users",
            "table_exists_action": "REPLACE",
            "skip_statistics": True
        }
        cmd = self.restore_mgr.build_impdp_command(profile, "TEST.DMP", "TEST.LOG", options)
        self.assertIn("impdp system/123@ORCL", cmd)
        self.assertIn("DIRECTORY=DPDUMP", cmd)
        self.assertIn("DUMPFILE=TEST.DMP", cmd)
        self.assertIn("LOGFILE=TEST.LOG", cmd)
        self.assertIn("SCHEMAS=HR,SCOTT", cmd)
        self.assertIn("REMAP_SCHEMA=HR:HR_NEW", cmd)
        self.assertIn("REMAP_TABLESPACE=TBS_DATA:USERS", cmd)
        self.assertIn("TABLE_EXISTS_ACTION=REPLACE", cmd)
        self.assertIn("EXCLUDE=STATISTICS", cmd)

    def test_remap_schema_validation(self):
        # Valid separate old and new schema arguments without any colons!
        res_sep = self.restore_mgr.sanitize_remap_schema("CON_SYSTEM", "VBANX")
        self.assertEqual(res_sep, "CON_SYSTEM:VBANX")

        # Valid with lowercase and extra spaces
        res_sep_spaces = self.restore_mgr.sanitize_remap_schema("  con_system  ", "  vbanx  ")
        self.assertEqual(res_sep_spaces, "CON_SYSTEM:VBANX")

        # Valid single pair with colon
        res = self.restore_mgr.sanitize_remap_schema("  vbanx : con_system  ")
        self.assertEqual(res, "VBANX:CON_SYSTEM")

        # Valid multiple pairs
        res2 = self.restore_mgr.sanitize_remap_schema("hr:hr_new, scott:scott_new")
        self.assertEqual(res2, "HR:HR_NEW,SCOTT:SCOTT_NEW")

        # Invalid when only one is provided without colon
        with self.assertRaises(ValueError):
            self.restore_mgr.sanitize_remap_schema("VBANX")

        with self.assertRaises(ValueError):
            self.restore_mgr.sanitize_remap_schema("", "VBANX")

    def test_remap_tablespace_validation(self):
        # Valid separate old and new tablespace arguments
        res_sep = self.restore_mgr.sanitize_remap_tablespace("DATA_TBS", "USERS")
        self.assertEqual(res_sep, "DATA_TBS:USERS")

        # Valid single pair
        res = self.restore_mgr.sanitize_remap_tablespace(" data_tbs : users ")
        self.assertEqual(res, "DATA_TBS:USERS")

        # Invalid when only one is provided without colon
        with self.assertRaises(ValueError):
            self.restore_mgr.sanitize_remap_tablespace("DATA_TBS")

    def test_send_file_to_docker_validation(self):
        # Create a dummy dump file
        dummy_file = Path(self.temp_dir) / "MANUAL_TEST.DMP"
        dummy_file.write_bytes(b"DUMMY_DATA" * 100)

        profile = {
            "container": "test_oracle_ctr",
            "container_dump_path": "/opt/oracle/dpdump",
            "username": "system",
            "password": "123",
            "service": "ORCL"
        }

        # Test with non-existent file
        ok, msg, cmd = self.restore_mgr.send_file_to_docker(profile, "C:\\non_existent_file_xyz.dmp")
        self.assertFalse(ok)
        self.assertIn("not found", msg.lower())

        # Test with non-running container
        ok2, msg2, cmd2 = self.restore_mgr.send_file_to_docker(profile, str(dummy_file))
        self.assertFalse(ok2)
        # It should report container status or docker not running


if __name__ == "__main__":
    unittest.main()
