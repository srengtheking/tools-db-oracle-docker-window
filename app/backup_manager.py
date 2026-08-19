"""
Oracle Data Pump Export (Backup) Manager.
Handles pre-flight checks, expdp command construction, directory setup,
streaming execution, and post-backup validation.
"""

import os
import re
import threading
from pathlib import Path
from typing import Dict, Any, Tuple, Optional, Callable
from app.docker_manager import DockerManager
from app.oracle_manager import OracleManager
from app.config_manager import ConfigManager
from app.logger import logger
from app.utils import generate_backup_filename, format_bytes, format_timestamp, sanitize_windows_path


class BackupManager:
    """
    Orchestrates Oracle Data Pump expdp backups inside Docker.
    """

    def __init__(
        self,
        docker_manager: DockerManager,
        oracle_manager: OracleManager,
        config_manager: ConfigManager
    ):
        self.docker_mgr = docker_manager
        self.oracle_mgr = oracle_manager
        self.config_mgr = config_manager

    def execute_backup(
        self,
        profile: Dict[str, Any],
        output_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[str, float], None]] = None,
        stop_event: Optional[threading.Event] = None,
        backup_type: str = "FULL",  # FULL, SCHEMA, TABLES
        custom_target: str = "",     # schema names or table names
        custom_prefix: str = "ORACLE_BACKUP"
    ) -> Tuple[bool, str, Optional[Path]]:
        """
        Run Oracle expdp backup.
        Returns (success: bool, message: str, generated_dmp_path: Optional[Path]).
        """
        container = profile.get("container", "").strip()
        user = profile.get("username", "system").strip()
        pwd = profile.get("password", "").strip()
        svc = profile.get("service", "ORCL").strip()
        win_folder_str = profile.get("windows_dump_path", "").strip()
        ctr_dump_path = profile.get("container_dump_path", "/opt/oracle/oradata/dpdump").strip()

        def _update_progress(status_text: str, percent: float):
            if progress_callback:
                progress_callback(status_text, percent)
            logger.info(status_text)

        # 1. Check Windows folder
        _update_progress("1/6 Checking backup folder...", 10)
        win_folder = Path(sanitize_windows_path(win_folder_str))
        try:
            win_folder.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            err = f"Failed to access or create Windows dump folder '{win_folder}': {e}"
            logger.error(err)
            return False, err, None

        # 2. Check Docker engine
        _update_progress("2/6 Checking Docker engine...", 20)
        docker_ok, docker_msg = self.docker_mgr.check_docker_engine()
        if not docker_ok:
            return False, f"Docker is not running: {docker_msg}", None

        # 3. Check Container status
        _update_progress(f"3/6 Checking container '{container}'...", 30)
        status, stat_msg = self.docker_mgr.check_container_status(container)
        if status != "running":
            return False, f"Container '{container}' is not running ({status}).", None

        # 4. Check Oracle DB Connection
        _update_progress("4/6 Testing Oracle connection...", 45)
        ora_ok, ora_info, ora_msg = self.oracle_mgr.test_oracle_connection(profile)
        if not ora_ok:
            return False, f"Oracle connection check failed: {ora_msg}", None

        # 5. Ensure Oracle DIRECTORY DPDUMP exists
        _update_progress("5/6 Configuring Oracle DIRECTORY DPDUMP...", 60)
        dir_ok, dir_msg = self.oracle_mgr.ensure_oracle_directory(profile, "DPDUMP")
        if not dir_ok:
            return False, f"Oracle DIRECTORY setup failed: {dir_msg}", None

        # 6. Generate filenames & construct expdp command
        dmp_file, log_file = generate_backup_filename(custom_prefix)
        _update_progress(f"6/6 Starting expdp backup -> {dmp_file}...", 75)

        # Build expdp parameter arguments
        expdp_args = [
            f"{user}/{pwd}@{svc}",
            "DIRECTORY=DPDUMP",
            f"DUMPFILE={dmp_file}",
            f"LOGFILE={log_file}"
        ]

        if backup_type == "SCHEMA" and custom_target.strip():
            expdp_args.append(f"SCHEMAS={custom_target.strip()}")
        elif backup_type == "TABLES" and custom_target.strip():
            expdp_args.append(f"TABLES={custom_target.strip()}")
        else:
            expdp_args.append("FULL=YES")

        expdp_cmd = f"expdp {' '.join(expdp_args)}"

        logger.info(f"Starting Data Pump Export: {dmp_file}")

        # Stream expdp execution inside container
        exit_code, full_output = self.docker_mgr.execute_in_container_stream(
            container_name=container,
            command_str=expdp_cmd,
            output_callback=output_callback,
            stop_event=stop_event,
            password_to_mask=pwd
        )

        # Inspect Data Pump output for success or fatal errors
        # expdp return codes: 0 = success, 5 = completed with warnings
        has_fatal = bool(re.search(r"Job \".*\" stopped due to fatal error", full_output, re.IGNORECASE))
        has_completed = bool(re.search(r"Job \".*\" successfully completed", full_output, re.IGNORECASE))

        # Check file in Windows folder
        expected_win_dmp = win_folder / dmp_file
        file_exists = expected_win_dmp.exists()
        file_size_str = format_bytes(expected_win_dmp.stat().st_size) if file_exists else "0 B"

        if (exit_code in [0, 5] or has_completed) and not has_fatal:
            now_str = format_timestamp(None)
            import datetime
            now_formatted = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # Update last_backup in profile
            active_profile_name = self.config_mgr.get_active_profile_name()
            self.config_mgr.update_timestamp(active_profile_name, "last_backup", now_formatted)

            _update_progress(f"Backup completed! ({file_size_str})", 100)
            success_msg = (
                f"Backup completed successfully!\n"
                f"Dump File: {dmp_file}\n"
                f"Log File: {log_file}\n"
                f"Location: {win_folder}\n"
                f"Size: {file_size_str}"
            )
            logger.success(f"Backup created: {expected_win_dmp} ({file_size_str})")
            return True, success_msg, expected_win_dmp if file_exists else None
        else:
            err_msg = (
                f"Backup failed or encountered errors (Exit Code: {exit_code}).\n"
                f"Please review the logs for detailed Data Pump error codes."
            )
            logger.error(err_msg)
            _update_progress("Backup failed.", 100)
            return False, err_msg, expected_win_dmp if file_exists else None
