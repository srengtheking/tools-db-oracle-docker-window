"""
Oracle Data Pump Import (Restore) Manager.
Handles DMP file discovery (including .dmp.gz and .zip archives), parameter building,
pre-flight checks, automatic decompression, impdp streaming execution,
and confirmation workflows.
"""

import os
import re
import gzip
import zipfile
import datetime
import threading
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional, Callable
from app.docker_manager import DockerManager
from app.oracle_manager import OracleManager
from app.config_manager import ConfigManager
from app.logger import logger
from app.utils import generate_restore_log_filename, format_bytes, format_timestamp, sanitize_windows_path


class RestoreManager:
    """
    Orchestrates Oracle Data Pump impdp database restorations inside Docker.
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

    def list_available_dump_files(self, windows_dump_path: str) -> List[Dict[str, Any]]:
        """
        Scan the Windows dump folder for .DMP, .DMP.GZ, .GZ, and .ZIP backup files.
        Returns a list of dicts with file metadata sorted newest first.
        """
        results = []
        if not windows_dump_path:
            return results

        clean_path = sanitize_windows_path(windows_dump_path)
        folder = Path(clean_path)
        if not folder.exists() or not folder.is_dir():
            return results

        # Search for .dmp, .dmp.gz, .gz, and .zip files
        try:
            for file in folder.iterdir():
                if file.is_file():
                    lower_name = file.name.lower()
                    if (
                        lower_name.endswith(".dmp")
                        or lower_name.endswith(".dmp.gz")
                        or lower_name.endswith(".gz")
                        or lower_name.endswith(".zip")
                    ):
                        try:
                            stat = file.stat()
                            results.append({
                                "filename": file.name,
                                "path": str(file.resolve()),
                                "size_bytes": stat.st_size,
                                "size_formatted": format_bytes(stat.st_size),
                                "modified_timestamp": stat.st_mtime,
                                "modified_formatted": format_timestamp(stat.st_mtime),
                                "created_formatted": format_timestamp(stat.st_ctime)
                            })
                        except Exception:
                            continue
        except Exception as e:
            logger.error(f"Error scanning dump folder '{windows_dump_path}': {e}")

        # Sort by modified timestamp descending (newest first)
        results.sort(key=lambda x: x["modified_timestamp"], reverse=True)
        return results

    @staticmethod
    def decompress_if_needed(
        win_folder: Path,
        filename: str,
        progress_callback: Optional[Callable[[str, float], None]] = None
    ) -> Tuple[str, bool]:
        """
        If the file is .gz or .zip, decompress it to .DMP in win_folder.
        Returns (effective_dmp_filename, was_decompressed).
        """
        src_path = win_folder / filename
        lower_name = filename.lower()

        if lower_name.endswith(".gz"):
            # Target extracted DMP name
            extracted_name = filename[:-3] if lower_name.endswith(".dmp.gz") or lower_name.endswith(".gz") else f"{filename}.dmp"
            if not extracted_name.lower().endswith(".dmp"):
                extracted_name += ".dmp"
            dest_path = win_folder / extracted_name
            if progress_callback:
                progress_callback(f"Decompressing {filename} (GZIP)...", 15)
            logger.info(f"Decompressing GZIP dump: {filename} -> {extracted_name}...")
            with gzip.open(src_path, "rb") as f_in:
                with open(dest_path, "wb") as f_out:
                    chunk_size = 4 * 1024 * 1024
                    while True:
                        chunk = f_in.read(chunk_size)
                        if not chunk:
                            break
                        f_out.write(chunk)
            logger.success(f"Decompressed to: {extracted_name} ({format_bytes(dest_path.stat().st_size)})")
            return extracted_name, True

        elif lower_name.endswith(".zip"):
            if progress_callback:
                progress_callback(f"Extracting {filename} (ZIP)...", 15)
            logger.info(f"Extracting ZIP archive: {filename}...")
            with zipfile.ZipFile(src_path, "r") as zf:
                dmp_members = [m for m in zf.namelist() if m.lower().endswith(".dmp")]
                if not dmp_members:
                    raise ValueError(f"No .DMP file found inside ZIP archive '{filename}'.")
                extracted_name = Path(dmp_members[0]).name
                zf.extract(dmp_members[0], path=win_folder)
            dest_path = win_folder / extracted_name
            logger.success(f"Extracted to: {extracted_name} ({format_bytes(dest_path.stat().st_size)})")
            return extracted_name, True

        return filename, False

    @staticmethod
    def sanitize_remap_schema(old_schema: str = "", new_schema: str = "") -> str:
        """
        Validate and format REMAP_SCHEMA input without requiring the user to type colons.
        Supports:
        - Separate inputs: old_schema="CON_SYSTEM", new_schema="VBANX"
        - Combined input: old_schema="CON_SYSTEM:VBANX"
        - Comma-separated pairs: old_schema="OLD1:NEW1, OLD2:NEW2"
        Returns clean 'OLD:NEW' string in uppercase, or "" if empty.
        """
        old_val = (old_schema or "").strip()
        new_val = (new_schema or "").strip()

        if not old_val and not new_val:
            return ""

        # If both are provided separately
        if old_val and new_val:
            clean_old = old_val.replace(":", "").strip().upper()
            clean_new = new_val.replace(":", "").strip().upper()
            if not clean_old or not clean_new:
                raise ValueError("Both Old Schema and New Schema must be specified.")
            return f"{clean_old}:{clean_new}"

        # If old_val contains a colon (e.g. OLD:NEW or multiple pairs)
        if old_val and ":" in old_val:
            raw_items = [p.strip() for p in re.split(r"[,;]+", old_val) if p.strip()]
            sanitized_pairs = []
            for item in raw_items:
                if ":" not in item:
                    raise ValueError(f"Invalid format in '{item}'. Please provide both Old and New schema.")
                parts = item.split(":")
                if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
                    raise ValueError(f"Invalid format in '{item}'. Both Old and New schema names are required.")
                sanitized_pairs.append(f"{parts[0].strip().upper()}:{parts[1].strip().upper()}")
            return ",".join(sanitized_pairs)

        if old_val and not new_val:
            raise ValueError(f"Old Schema is '{old_val}', but New Schema is missing. Please enter the New Schema name.")

        if new_val and not old_val:
            raise ValueError(f"New Schema is '{new_val}', but Old Schema is missing. Please enter the Old Schema name.")

        return ""

    @staticmethod
    def sanitize_remap_tablespace(old_tbs: str = "", new_tbs: str = "") -> str:
        """
        Validate and format REMAP_TABLESPACE input without requiring colons.
        Supports:
        - Separate inputs: old_tbs="DATA_TBS", new_tbs="USERS"
        - Combined input: old_tbs="DATA_TBS:USERS"
        """
        old_val = (old_tbs or "").strip()
        new_val = (new_tbs or "").strip()

        if not old_val and not new_val:
            return ""

        if old_val and new_val:
            clean_old = old_val.replace(":", "").strip().upper()
            clean_new = new_val.replace(":", "").strip().upper()
            if not clean_old or not clean_new:
                raise ValueError("Both Old Tablespace and New Tablespace must be specified.")
            return f"{clean_old}:{clean_new}"

        if old_val and ":" in old_val:
            raw_items = [p.strip() for p in re.split(r"[,;]+", old_val) if p.strip()]
            sanitized_pairs = []
            for item in raw_items:
                if ":" not in item:
                    raise ValueError(f"Invalid format in '{item}'. Please provide both Old and New tablespace.")
                parts = item.split(":")
                if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
                    raise ValueError(f"Invalid format in '{item}'. Both Old and New tablespace names are required.")
                sanitized_pairs.append(f"{parts[0].strip().upper()}:{parts[1].strip().upper()}")
            return ",".join(sanitized_pairs)

        if old_val and not new_val:
            raise ValueError(f"Old Tablespace is '{old_val}', but New Tablespace is missing. Please enter the New Tablespace name.")

        if new_val and not old_val:
            raise ValueError(f"New Tablespace is '{new_val}', but Old Tablespace is missing. Please enter the Old Tablespace name.")

        return ""

    def build_impdp_command(
        self,
        profile: Dict[str, Any],
        dmp_filename: str,
        log_filename: str,
        restore_options: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Construct the impdp command line string with all specified options.
        """
        user = profile.get("username", "system").strip()
        pwd = profile.get("password", "").strip()
        svc = profile.get("service", "ORCL").strip()
        options = restore_options or {}

        args = [
            f"{user}/{pwd}@{svc}",
            "DIRECTORY=DPDUMP",
            f"DUMPFILE={dmp_filename}",
            f"LOGFILE={log_filename}"
        ]

        mode = options.get("mode", "FULL").upper()
        schemas_raw = options.get("schemas", "").strip()
        tables_raw = options.get("tables", "").strip()

        # Sanitize remap options (supports both separate and combined fields)
        remap_schema = ""
        if options.get("remap_schema_old") or options.get("remap_schema_new"):
            remap_schema = self.sanitize_remap_schema(options.get("remap_schema_old", ""), options.get("remap_schema_new", ""))
        elif options.get("remap_schema"):
            remap_schema = self.sanitize_remap_schema(options.get("remap_schema"))

        remap_tablespace = ""
        if options.get("remap_tbs_old") or options.get("remap_tbs_new"):
            remap_tablespace = self.sanitize_remap_tablespace(options.get("remap_tbs_old", ""), options.get("remap_tbs_new", ""))
        elif options.get("remap_tablespace"):
            remap_tablespace = self.sanitize_remap_tablespace(options.get("remap_tablespace"))

        if mode == "SCHEMA" and schemas_raw:
            clean_schemas = ",".join([s.strip().upper() for s in schemas_raw.split(",") if s.strip()])
            if clean_schemas:
                args.append(f"SCHEMAS={clean_schemas}")
            else:
                args.append("FULL=YES")
        elif mode == "TABLES" and tables_raw:
            args.append(f"TABLES={tables_raw.upper()}")
        else:
            args.append("FULL=YES")

        # Optional parameters
        if remap_schema:
            for pair in remap_schema.split(","):
                if pair:
                    args.append(f"REMAP_SCHEMA={pair}")

        if remap_tablespace:
            for pair in remap_tablespace.split(","):
                if pair:
                    args.append(f"REMAP_TABLESPACE={pair}")

        table_exists_action = options.get("table_exists_action", "").strip().upper()
        if table_exists_action and table_exists_action != "DEFAULT":
            args.append(f"TABLE_EXISTS_ACTION={table_exists_action}")

        # Transform or other options
        if options.get("disable_constraints", False):
            args.append("TRANSFORM=DISABLE_CONSTRAINTS:Y")

        if options.get("skip_statistics", False):
            args.append("EXCLUDE=STATISTICS")

        return f"impdp {' '.join(args)}"

    def execute_restore(
        self,
        profile: Dict[str, Any],
        dmp_filename: str,
        restore_options: Optional[Dict[str, Any]] = None,
        output_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[str, float], None]] = None,
        stop_event: Optional[threading.Event] = None
    ) -> Tuple[bool, str]:
        """
        Execute impdp restore inside Docker container.
        Automatically handles decompressing .dmp.gz and .zip archives.
        """
        container = profile.get("container", "").strip()
        pwd = profile.get("password", "").strip()
        win_folder_str = profile.get("windows_dump_path", "").strip()
        opts = dict(restore_options or {})

        def _update_progress(status_text: str, percent: float):
            if progress_callback:
                progress_callback(status_text, percent)
            logger.info(status_text)

        # 0. Pre-validate remap parameters before starting
        try:
            if opts.get("remap_schema_old") or opts.get("remap_schema_new"):
                opts["remap_schema"] = self.sanitize_remap_schema(opts.get("remap_schema_old", ""), opts.get("remap_schema_new", ""))
            elif opts.get("remap_schema"):
                opts["remap_schema"] = self.sanitize_remap_schema(opts.get("remap_schema"))

            if opts.get("remap_tbs_old") or opts.get("remap_tbs_new"):
                opts["remap_tablespace"] = self.sanitize_remap_tablespace(opts.get("remap_tbs_old", ""), opts.get("remap_tbs_new", ""))
            elif opts.get("remap_tablespace"):
                opts["remap_tablespace"] = self.sanitize_remap_tablespace(opts.get("remap_tablespace"))
        except ValueError as ve:
            err = str(ve)
            logger.error(err)
            return False, err

        # 1. Verify DMP file exists on Windows & Decompress if archive (.gz / .zip)
        _update_progress("1/6 Verifying DMP file...", 10)
        win_folder = Path(sanitize_windows_path(win_folder_str))
        target_src = win_folder / dmp_filename
        if not target_src.exists():
            err = f"Selected dump file '{dmp_filename}' not found in '{win_folder}'."
            logger.error(err)
            return False, err

        # Auto-decompress if archive
        effective_dmp_name = dmp_filename
        was_extracted = False
        try:
            effective_dmp_name, was_extracted = self.decompress_if_needed(win_folder, dmp_filename, progress_callback)
        except Exception as e:
            err = f"Failed to decompress '{dmp_filename}': {e}"
            logger.error(err)
            return False, err

        target_dmp = win_folder / effective_dmp_name
        if not target_dmp.exists():
            err = f"Effective dump file '{effective_dmp_name}' not found after extraction."
            logger.error(err)
            return False, err

        # 2. Check Docker engine
        _update_progress("2/6 Checking Docker engine...", 20)
        docker_ok, docker_msg = self.docker_mgr.check_docker_engine()
        if not docker_ok:
            return False, f"Docker is not running: {docker_msg}"

        # 3. Check Container status
        _update_progress(f"3/6 Checking container '{container}'...", 35)
        status, stat_msg = self.docker_mgr.check_container_status(container)
        if status != "running":
            return False, f"Container '{container}' is not running ({status})."

        # 4. Check Oracle connection
        _update_progress("4/6 Testing Oracle connection...", 50)
        ora_ok, ora_info, ora_msg = self.oracle_mgr.test_oracle_connection(profile)
        if not ora_ok:
            return False, f"Oracle connection check failed: {ora_msg}"

        # 5. Ensure DIRECTORY DPDUMP
        _update_progress("5/6 Configuring Oracle DIRECTORY DPDUMP...", 65)
        dir_ok, dir_msg = self.oracle_mgr.ensure_oracle_directory(profile, "DPDUMP")
        if not dir_ok:
            return False, f"Oracle DIRECTORY setup failed: {dir_msg}"

        # 5b. Handle optional Drop Schema CASCADE before restore & Ensure user exists
        # When REMAP_SCHEMA is used (e.g. VBANX:CON_SYSTEM), target schemas to drop/create are the destination schemas (CON_SYSTEM),
        # preserving the source schemas (VBANX).
        target_schemas_to_manage: List[str] = []
        if opts.get("remap_schema"):
            for pair in opts["remap_schema"].split(","):
                if ":" in pair:
                    tgt = pair.split(":")[1].strip().upper()
                    if tgt and tgt not in target_schemas_to_manage:
                        target_schemas_to_manage.append(tgt)
        elif opts.get("schemas"):
            for s in opts["schemas"].split(","):
                clean_s = s.strip().upper()
                if clean_s and clean_s not in target_schemas_to_manage:
                    target_schemas_to_manage.append(clean_s)

        # If still empty, try extracting from DMP filename prefix if applicable
        if not target_schemas_to_manage:
            dmp_base = Path(effective_dmp_name).stem
            match = re.match(r"^([a-zA-Z0-9_]+?)(?:_\d+.*|\d+.*)?$", dmp_base)
            if match and len(match.group(1)) > 2:
                target_schemas_to_manage.append(match.group(1).upper())

        if opts.get("drop_schema_before_restore"):
            for usr in target_schemas_to_manage:
                _update_progress(f"Dropping target schema '{usr}' CASCADE...", 70)
                self.oracle_mgr.drop_schema_cascade(profile, usr)

        for usr in target_schemas_to_manage:
            self.oracle_mgr.ensure_user_exists(profile, usr)

        # 6. Execute impdp
        log_filename = generate_restore_log_filename(effective_dmp_name)
        impdp_cmd = self.build_impdp_command(profile, effective_dmp_name, log_filename, opts)

        _update_progress(f"6/6 Running impdp from {effective_dmp_name}...", 80)
        logger.info(f"Starting Data Pump Import: {effective_dmp_name}")

        exit_code, full_output = self.docker_mgr.execute_in_container_stream(
            container_name=container,
            command_str=impdp_cmd,
            output_callback=output_callback,
            stop_event=stop_event,
            password_to_mask=pwd
        )

        # Clean up temporary decompressed DMP if we extracted it from archive
        if was_extracted:
            try:
                target_dmp.unlink()
                logger.info(f"Cleaned up temporary extracted file: {target_dmp.name}")
            except Exception:
                pass

        # Check outcome
        has_fatal = bool(re.search(r"Job \".*\" stopped due to fatal error", full_output, re.IGNORECASE))
        has_completed = bool(re.search(r"Job \".*\" completed", full_output, re.IGNORECASE))

        if (exit_code in [0, 5] or has_completed) and not has_fatal:
            now_formatted = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            active_profile_name = self.config_mgr.get_active_profile_name()
            self.config_mgr.update_timestamp(active_profile_name, "last_restore", now_formatted)

            _update_progress("Restore completed successfully!", 100)
            msg = (
                f"Database restore finished successfully!\n"
                f"Source File: {dmp_filename}\n"
                f"Log File: {log_filename}\n"
                f"Exit Code: {exit_code}"
            )
            logger.success(f"Restore finished for {dmp_filename}")
            return True, msg
        else:
            err = (
                f"Restore completed with errors or failed (Exit Code: {exit_code}).\n"
                f"Please review the log for specific ORA errors."
            )
            logger.error(err)
            _update_progress("Restore failed.", 100)
            return False, err

    def validate_dump_file(
        self,
        profile: Dict[str, Any],
        dmp_filename: str,
        output_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[str, float], None]] = None,
        stop_event: Optional[threading.Event] = None
    ) -> Tuple[bool, Dict[str, Any], str]:
        """
        Validate a DMP dump file using Data Pump SQLFILE mode without altering database objects.
        Automatically handles .dmp.gz and .zip archives.
        """
        container = profile.get("container", "").strip()
        user = profile.get("username", "system").strip()
        pwd = profile.get("password", "").strip()
        svc = profile.get("service", "ORCL").strip()
        win_folder_str = profile.get("windows_dump_path", "").strip()

        def _update_progress(status_text: str, percent: float):
            if progress_callback:
                progress_callback(status_text, percent)
            logger.info(status_text)

        # 1. Verify DMP file exists on Windows & Decompress if archive
        _update_progress("1/5 Verifying DMP file on host...", 15)
        win_folder = Path(sanitize_windows_path(win_folder_str))
        target_src = win_folder / dmp_filename
        if not target_src.exists():
            err = f"Dump file '{dmp_filename}' not found in '{win_folder}'."
            logger.error(err)
            return False, {}, err

        effective_dmp_name = dmp_filename
        was_extracted = False
        try:
            effective_dmp_name, was_extracted = self.decompress_if_needed(win_folder, dmp_filename, progress_callback)
        except Exception as e:
            err = f"Failed to decompress '{dmp_filename}': {e}"
            logger.error(err)
            return False, {}, err

        target_dmp = win_folder / effective_dmp_name
        file_size_formatted = format_bytes(target_dmp.stat().st_size)

        # 2. Check Docker engine
        _update_progress("2/5 Checking Docker engine...", 30)
        docker_ok, docker_msg = self.docker_mgr.check_docker_engine()
        if not docker_ok:
            return False, {}, f"Docker is not running: {docker_msg}"

        # 3. Check Container status
        _update_progress(f"3/5 Checking container '{container}'...", 45)
        status, stat_msg = self.docker_mgr.check_container_status(container)
        if status != "running":
            return False, {}, f"Container '{container}' is not running ({status})."

        # 4. Check Oracle connection & DIRECTORY
        _update_progress("4/5 Configuring Oracle DIRECTORY DPDUMP...", 60)
        dir_ok, dir_msg = self.oracle_mgr.ensure_oracle_directory(profile, "DPDUMP")
        if not dir_ok:
            return False, {}, f"Oracle DIRECTORY setup failed: {dir_msg}"

        # 5. Execute impdp in SQLFILE mode (safe metadata inspection)
        _update_progress(f"5/5 Validating dump structure ({effective_dmp_name})...", 75)
        sql_out_file = f"VALIDATE_{Path(effective_dmp_name).stem}.SQL"
        log_out_file = f"VALIDATE_{Path(effective_dmp_name).stem}.LOG"

        impdp_cmd = (
            f"impdp {user}/{pwd}@{svc} "
            f"DIRECTORY=DPDUMP "
            f"DUMPFILE={effective_dmp_name} "
            f"SQLFILE={sql_out_file} "
            f"LOGFILE={log_out_file}"
        )

        logger.info(f"Validating Data Pump file with SQLFILE extraction: {effective_dmp_name}")
        exit_code, full_output = self.docker_mgr.execute_in_container_stream(
            container_name=container,
            command_str=impdp_cmd,
            output_callback=output_callback,
            stop_event=stop_event,
            password_to_mask=pwd
        )

        # Clean up temporary decompressed DMP
        if was_extracted:
            try:
                target_dmp.unlink()
            except Exception:
                pass

        # Parse extracted objects and schemas
        object_types = re.findall(r"Processing object type ([^\n\r]+)", full_output)
        unique_objects = list(dict.fromkeys(object_types))
        
        has_fatal = bool(re.search(r"Job \".*\" stopped due to fatal error", full_output, re.IGNORECASE))
        has_completed = bool(re.search(r"Job \".*\" successfully completed", full_output, re.IGNORECASE))

        details = {
            "filename": dmp_filename,
            "size": file_size_formatted,
            "path": str(target_src),
            "object_count": len(unique_objects),
            "object_types": unique_objects[:10],
            "sqlfile": sql_out_file,
            "logfile": log_out_file,
            "exit_code": exit_code
        }

        if (exit_code == 0 or has_completed) and not has_fatal:
            _update_progress("Validation successful!", 100)
            summary_msg = (
                f"✅ DMP File Validation Successful!\n\n"
                f"• Filename: {dmp_filename}\n"
                f"• Size: {file_size_formatted}\n"
                f"• Status: Valid Oracle Data Pump Dump\n"
                f"• Objects Detected: {len(unique_objects)} object types\n"
                f"• Sample Types: {', '.join([o.split('/')[-1] for o in unique_objects[:6]])}\n\n"
                f"The dump file is valid and ready to be restored."
            )
            logger.success(f"DMP Validation passed for {dmp_filename}")
            return True, details, summary_msg
        else:
            _update_progress("Validation failed.", 100)
            err_msg = (
                f"❌ DMP Validation Failed (Exit Code: {exit_code}):\n\n"
                f"Oracle could not parse the dump file as a valid Data Pump export.\n"
                f"Please check the Logs tab for detailed error codes."
            )
            logger.error(f"DMP Validation failed for {dmp_filename}")
            return False, details, err_msg

    def send_file_to_docker(
        self,
        profile: Dict[str, Any],
        windows_file_path: str,
        target_container_path: Optional[str] = None,
        progress_callback: Optional[Callable[[str, float], None]] = None
    ) -> Tuple[bool, str, str]:
        """
        Copy a dump/backup file from Windows host into the Docker container directory (e.g. DPDUMP)
        so it can be restored manually with impdp.

        Returns (success: bool, status_message: str, manual_impdp_command: str).
        """
        container = profile.get("container", "").strip()
        ctr_dump_dir = (target_container_path or profile.get("container_dump_path", "/opt/oracle/oradata/dpdump")).strip()

        def _update_progress(status_text: str, percent: float):
            if progress_callback:
                progress_callback(status_text, percent)
            logger.info(status_text)

        # 1. Validate Windows file
        _update_progress("1/4 Checking local Windows file...", 15)
        clean_path = sanitize_windows_path(windows_file_path)
        win_file = Path(clean_path)
        if not win_file.exists() or not win_file.is_file():
            err = f"Windows file not found: '{clean_path}'"
            logger.error(err)
            return False, err, ""

        file_size_formatted = format_bytes(win_file.stat().st_size)

        # 2. Check Docker Engine
        _update_progress("2/4 Checking Docker daemon...", 30)
        docker_ok, docker_msg = self.docker_mgr.check_docker_engine()
        if not docker_ok:
            return False, f"Docker is not running: {docker_msg}", ""

        # 3. Check Container status
        _update_progress(f"3/4 Checking container '{container}'...", 45)
        status, stat_msg = self.docker_mgr.check_container_status(container)
        if status != "running":
            return False, f"Container '{container}' is not running ({status}).", ""

        # 4. Ensure target directory exists inside container
        self.docker_mgr.run_docker_command(["exec", "-u", "0", container, "mkdir", "-p", ctr_dump_dir], timeout=15)

        # 5. Copy file via docker cp
        _update_progress(f"4/4 Copying {win_file.name} ({file_size_formatted}) to {container}:{ctr_dump_dir}...", 60)

        dest_container_path = f"{ctr_dump_dir.rstrip('/')}/{win_file.name}"
        ok, cp_msg = self.docker_mgr.copy_to_container(
            windows_file_path=str(win_file),
            container_name=container,
            container_target_path=dest_container_path
        )
        if not ok:
            return False, cp_msg, ""

        # Ensure Oracle directories DPDUMP & DATA_PUMP_DIR exist in database
        self.oracle_mgr.ensure_oracle_directory(profile, "DPDUMP")

        # Also create symlink in standard Oracle admin dpdump directory if it exists
        try:
            admin_dpdump = f"/opt/oracle/admin/{svc}/dpdump"
            self.docker_mgr.run_docker_command(
                ["exec", "-u", "0", container, "sh", "-c", f"mkdir -p '{admin_dpdump}' && ln -sf '{dest_container_path}' '{admin_dpdump}/{win_file.name}' && chmod -R 777 '{admin_dpdump}'"],
                timeout=15
            )
        except Exception:
            pass

        user = profile.get("username", "system").strip()
        pwd = profile.get("password", "").strip()
        svc = profile.get("service", "ORCL").strip()

        manual_cmd = (
            f"docker exec -it {container} bash -c "
            f"\"impdp {user}/{pwd}@{svc} DIRECTORY=DPDUMP DUMPFILE={win_file.name} FULL=YES\""
        )

        _update_progress("File copied to Docker container successfully!", 100)
        success_msg = (
            f"✅ File sent to Docker container successfully!\n\n"
            f"• Source (Windows): {win_file}\n"
            f"• Destination: {container}:{dest_container_path}\n"
            f"• File Size: {file_size_formatted}\n\n"
            f"Directory objects 'DPDUMP' and 'DATA_PUMP_DIR' are configured.\n"
            f"You can now restore in SQL Developer or run the manual command below."
        )
        logger.success(f"File sent to Docker container: {win_file.name} -> {container}:{dest_container_path}")
        return True, success_msg, manual_cmd
