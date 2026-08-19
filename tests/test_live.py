"""
Live test script for Oracle Docker DB Tool against active Oracle Docker container.
"""

import sys
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.config_manager import ConfigManager
from app.profile_manager import ProfileManager
from app.docker_manager import DockerManager
from app.oracle_manager import OracleManager
from app.restore_manager import RestoreManager
from app.backup_manager import BackupManager

def run_live_tests():
    print("==================================================")
    print("      LIVE TEST: Oracle Docker DB Tool            ")
    print("==================================================")

    cfg = ConfigManager()
    pm = ProfileManager(cfg)
    prof = pm.get_active_profile_data()
    dm = DockerManager()
    om = OracleManager(dm)
    rm = RestoreManager(dm, om, cfg)
    bm = BackupManager(dm, om, cfg)

    # 1. Docker Engine
    print("\n[TEST 1] Checking Docker Engine...")
    dock_ok, dock_msg = dm.check_docker_engine()
    print(f"  Result: {'PASS' if dock_ok else 'FAIL'} - {dock_msg}")

    # 2. Container Status
    print(f"\n[TEST 2] Checking Container '{prof.get('container')}'...")
    ctr_stat, ctr_msg = dm.check_container_status(prof.get("container", ""))
    print(f"  Result: {'PASS' if ctr_stat == 'running' else 'FAIL'} - Status: {ctr_stat} ({ctr_msg})")

    # 3. Oracle DB Connection
    print("\n[TEST 3] Testing Oracle SQL*Plus Connection...")
    ora_ok, ora_info, ora_msg = om.test_oracle_connection(prof)
    print(f"  Result: {'PASS' if ora_ok else 'FAIL'} - {ora_msg}")
    if ora_ok:
        print(f"  Database Name: {ora_info.get('name')}, Open Mode: {ora_info.get('open_mode')}")

    # 4. Mount Validation
    print("\n[TEST 4] Validating Docker Bind Mounts...")
    m_stat, m_msg, mounts = dm.validate_mount_path(
        prof.get("container", ""),
        prof.get("windows_dump_path", ""),
        prof.get("container_dump_path", "")
    )
    print(f"  Result: {m_stat}")
    print(f"  Details:\n{m_msg}")

    # 5. Oracle DIRECTORY DPDUMP Setup
    print("\n[TEST 5] Configuring Oracle DIRECTORY DPDUMP...")
    dir_ok, dir_msg = om.ensure_oracle_directory(prof, "DPDUMP")
    print(f"  Result: {'PASS' if dir_ok else 'FAIL'} - {dir_msg}")

    # 6. DMP File Discovery
    print(f"\n[TEST 6] Discovering DMP files in '{prof.get('windows_dump_path')}'...")
    dmp_list = rm.list_available_dump_files(prof.get("windows_dump_path", ""))
    print(f"  Found {len(dmp_list)} dump file(s):")
    for f in dmp_list:
        print(f"    • {f['filename']} ({f['size_formatted']}, modified: {f['modified_formatted']})")

    # 7. Deep DMP Validation (SQLFILE mode)
    if dmp_list:
        target_dmp = dmp_list[0]["filename"]
        print(f"\n[TEST 7] Running Deep Validation on '{target_dmp}' via impdp SQLFILE mode...")
        v_ok, v_details, v_msg = rm.validate_dump_file(prof, target_dmp)
        print(f"  Validation Result: {'PASS' if v_ok else 'FAIL'}")
        print(f"  Objects Detected: {v_details.get('object_count')}")
        print(f"  Sample Objects: {v_details.get('object_types')}")
        print(f"  Exit Code: {v_details.get('exit_code')}")

    print("\n==================================================")
    print("      ALL LIVE TESTS COMPLETED                    ")
    print("==================================================")

if __name__ == "__main__":
    run_live_tests()
