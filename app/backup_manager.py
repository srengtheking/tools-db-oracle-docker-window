"""
Oracle Data Pump Export (Backup) Manager.
Handles pre-flight checks, expdp command construction, directory setup,
streaming execution, compression (Oracle Native / GZIP / ZIP), and post-backup validation.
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
        custom_prefix: str = "ORACLE_BACKUP",
        compress: bool = True,
        compress_format: str = "GZIP"  # GZIP, ZIP, ORACLE_NATIVE, METADATA_ONLY
    ) -> Tuple[bool, str, Optional[Path]]:
        """
        Run Oracle expdp backup with optional compression.
        Returns (success: bool, message: str, generated_dmp_path: Optional[Path]).
        """
        container = profile.get("container", "").strip()
        user = profile.get("username", "system").strip()
        pwd = profile.get("password", "").strip()
        svc = profile.get("service", "ORCL").strip()
        win_folder_str = profile.get("windows_dump_path", "").strip()
        ctr_dump_path = (profile.get("container_dump_path") or "/opt/oracle/oradata/dpdump").strip()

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

        # 3b. Work out the shared folder from the container's folder mapping
        paths_ok, profile, paths_msg = self.docker_mgr.resolve_profile_paths(profile)
        if not paths_ok:
            return False, f"Dump folder mapping problem:\n{paths_msg}", None
        win_folder = Path(profile["windows_dump_path"])
        ctr_dump_path = profile["container_dump_path"]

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
        _update_progress(f"6/6 Starting expdp backup -> {dmp_file}...", 70)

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

        # Native Oracle COMPRESSION parameter if selected
        if compress and compress_format == "ORACLE_NATIVE":
            expdp_args.append("COMPRESSION=ALL")
        elif compress and compress_format == "METADATA_ONLY":
            expdp_args.append("COMPRESSION=METADATA_ONLY")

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

        # Handle Oracle Standard Edition license limitation (ORA-00439) with smart auto-fallback
        if "ORA-00439" in full_output and compress_format == "ORACLE_NATIVE":
            logger.warning("Oracle Standard Edition does not support native COMPRESSION=ALL (ORA-00439). Retrying with universal GZIP compression...")
            _update_progress("Standard Edition detected (ORA-00439). Auto-switching to GZIP compression...", 72)
            fallback_args = [a for a in expdp_args if not a.startswith("COMPRESSION=")]
            fallback_cmd = f"expdp {' '.join(fallback_args)}"
            exit_code, full_output = self.docker_mgr.execute_in_container_stream(
                container_name=container,
                command_str=fallback_cmd,
                output_callback=output_callback,
                stop_event=stop_event,
                password_to_mask=pwd
            )
            compress_format = "GZIP"

        # Inspect Data Pump output for success or fatal errors
        # expdp return codes: 0 = success, 5 = completed with warnings
        has_fatal = bool(re.search(r"Job \".*\" stopped due to fatal error", full_output, re.IGNORECASE))
        has_completed = bool(re.search(r"Job \".*\" successfully completed", full_output, re.IGNORECASE))

        # Check file in Windows folder
        expected_win_dmp = win_folder / dmp_file
        file_exists = expected_win_dmp.exists()
        raw_size = expected_win_dmp.stat().st_size if file_exists else 0
        file_size_str = format_bytes(raw_size)


        if (exit_code in [0, 5] or has_completed) and not has_fatal and file_exists:
            final_file_path = expected_win_dmp
            final_filename = dmp_file
            savings_note = ""

            # Perform high-ratio post-export compression (GZIP or ZIP)
            if compress and compress_format in ["GZIP", "ZIP"]:
                _update_progress(f"Compressing backup file with {compress_format}...", 85)
                if compress_format == "GZIP":
                    ok, gz_path, savings_str = self.compress_file_gzip(expected_win_dmp, progress_callback)
                    if ok:
                        final_file_path = gz_path
                        final_filename = gz_path.name
                        savings_note = f"\nCompression: {savings_str}"
                elif compress_format == "ZIP":
                    ok, zip_path, savings_str = self.compress_file_zip(expected_win_dmp, progress_callback)
                    if ok:
                        final_file_path = zip_path
                        final_filename = zip_path.name
                        savings_note = f"\nCompression: {savings_str}"

            import datetime
            now_formatted = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # Update last_backup in profile
            active_profile_name = self.config_mgr.get_active_profile_name()
            self.config_mgr.update_timestamp(active_profile_name, "last_backup", now_formatted)

            final_size_str = format_bytes(final_file_path.stat().st_size) if final_file_path.exists() else file_size_str
            _update_progress(f"Backup completed! ({final_size_str})", 100)
            success_msg = (
                f"Backup completed successfully!\n"
                f"Dump File: {final_filename}\n"
                f"Log File: {log_file}\n"
                f"Location: {win_folder}\n"
                f"Final Size: {final_size_str}{savings_note}"
            )
            logger.success(f"Backup created: {final_file_path} ({final_size_str})")
            return True, success_msg, final_file_path
        else:
            err_msg = (
                f"Backup failed or encountered errors (Exit Code: {exit_code}).\n"
                f"Please review the logs for detailed Data Pump error codes."
            )
            logger.error(err_msg)
            _update_progress("Backup failed.", 100)
            return False, err_msg, expected_win_dmp if file_exists else None

    @staticmethod
    def compress_file_gzip(source_file: Path, progress_callback: Optional[Callable[[str, float], None]] = None) -> Tuple[bool, Path, str]:
        """
        Compress source_file into source_file.gz using buffered chunks.
        Removes the original uncompressed file upon completion to save disk space.
        """
        import gzip
        target_gz = source_file.with_name(source_file.name + ".gz")
        total_size = source_file.stat().st_size
        bytes_read = 0
        chunk_size = 4 * 1024 * 1024  # 4MB buffer

        logger.info(f"GZIP compressing {source_file.name} ({format_bytes(total_size)})...")
        with open(source_file, "rb") as f_in:
            with gzip.open(target_gz, "wb", compresslevel=6) as f_out:
                while True:
                    chunk = f_in.read(chunk_size)
                    if not chunk:
                        break
                    f_out.write(chunk)
                    bytes_read += len(chunk)
                    if progress_callback and total_size > 0:
                        pct = 85 + (bytes_read / total_size) * 14
                        progress_callback(f"Compressing with GZIP... ({format_bytes(bytes_read)} / {format_bytes(total_size)})", pct)

        compressed_size = target_gz.stat().st_size
        ratio = (1 - (compressed_size / total_size)) * 100 if total_size > 0 else 0
        savings_str = f"{format_bytes(total_size)} -> {format_bytes(compressed_size)} ({ratio:.1f}% saved)"
        
        # Remove raw uncompressed file to save disk space
        try:
            source_file.unlink()
        except Exception:
            pass

        logger.success(f"Compression completed: {target_gz.name} ({savings_str})")
        return True, target_gz, savings_str

    @staticmethod
    def compress_file_zip(source_file: Path, progress_callback: Optional[Callable[[str, float], None]] = None) -> Tuple[bool, Path, str]:
        """
        Compress source_file into a .zip archive.
        Removes the original uncompressed file upon completion to save disk space.
        """
        import zipfile
        target_zip = source_file.with_name(source_file.stem + ".zip")
        total_size = source_file.stat().st_size
        
        logger.info(f"ZIP compressing {source_file.name} ({format_bytes(total_size)})...")
        with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.write(source_file, arcname=source_file.name)

        compressed_size = target_zip.stat().st_size
        ratio = (1 - (compressed_size / total_size)) * 100 if total_size > 0 else 0
        savings_str = f"{format_bytes(total_size)} -> {format_bytes(compressed_size)} ({ratio:.1f}% saved)"

        try:
            source_file.unlink()
        except Exception:
            pass

        logger.success(f"ZIP compression completed: {target_zip.name} ({savings_str})")
        return True, target_zip, savings_str

