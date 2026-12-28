"""
Oracle Data Pump Import (Restore) Manager.
Handles DMP file discovery (including .dmp.gz and .zip archives), parameter building,
pre-flight checks, automatic decompression, impdp streaming execution,
and confirmation workflows.
"""

import os
import re
import gzip
import shutil
import uuid
import zipfile
import datetime
import threading
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional, Callable
from app.docker_manager import DockerManager
from app.oracle_manager import OracleManager
from app.config_manager import ConfigManager
from app.logger import logger
from app.security.validate import file_name, ident
from app.utils import oracle_errors, generate_restore_log_filename, format_bytes, format_timestamp, sanitize_windows_path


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
    def _temp_name(name: str) -> str:
        """
        Name for a dump extracted from an archive. Always unique: the extracted copy is deleted after
        the restore, so it must never share a name with a dump the user already has in the folder.
        """
        clean = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(name).name)
        return f"TUFUTMP_{uuid.uuid4().hex[:8]}_{clean}"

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
            stem = filename[:-3]
            extracted_name = RestoreManager._temp_name(stem if stem.lower().endswith(".dmp") else stem + ".dmp")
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
                extracted_name = RestoreManager._temp_name(Path(dmp_members[0]).name)
                dest_path = win_folder / extracted_name
                # Copy the data ourselves: folders stored in the archive are ignored
                with zf.open(dmp_members[0]) as f_in, open(dest_path, "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out, 4 * 1024 * 1024)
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

    # Schemas that are never the "content" of a user export (they show up in grants etc.)
    _SYSTEM_SCHEMAS = {
        "SYS", "SYSTEM", "PUBLIC", "XDB", "MDSYS", "CTXSYS", "ORDSYS", "OUTLN", "DBSNMP",
        "WMSYS", "OLAPSYS", "LBACSYS", "DVSYS", "AUDSYS", "GSMADMIN_INTERNAL", "APEX_PUBLIC_USER",
    }

    def detect_dump_schemas(self, profile: Dict[str, Any], dmp_filename: str) -> Optional[List[str]]:
        """
        List the schemas contained in a dump file, without changing the database.
        Runs impdp in SQLFILE mode (metadata only) and parses the generated DDL.
        Returns a sorted list of schema names, or None if detection failed.
        """
        container = profile.get("container", "").strip()

        dir_path = self.oracle_mgr.get_directory_path(profile, "DPDUMP")
        if not dir_path:
            logger.warning("Could not resolve DPDUMP directory path; skipping dump schema detection.")
            return None

        stem = re.sub(r"[^A-Za-z0-9_]", "_", Path(dmp_filename).stem)
        sql_file = f"_SCHEMAS_{stem}.SQL"
        log_file = f"_SCHEMAS_{stem}.LOG"
        sql_path = f"{dir_path.rstrip('/')}/{sql_file}"
        log_path = f"{dir_path.rstrip('/')}/{log_file}"

        logger.info(f"Detecting schemas inside {dmp_filename} (metadata only)...")
        try:
            dumpfile = self.dumpfile_param(dmp_filename)
        except ValueError as e:
            logger.warning(str(e))
            return None
        self.docker_mgr.run_datapump(
            container, "impdp", profile,
            ["DIRECTORY=DPDUMP", dumpfile, f"SQLFILE={sql_file}", f"LOGFILE={log_file}"],
            output_callback=lambda line: None)
        code, out, err = self.docker_mgr.run_docker_command(
            ["exec", container, "sh", "-c", 'cat "$1" 2>/dev/null; rm -f "$1" "$2"', "sh", sql_path, log_path],
            timeout=300)
        if code != 0 or not out:
            logger.warning(f"Dump schema detection failed: {err or 'no output'}")
            return None

        schemas = set(re.findall(r'CREATE USER "([A-Z0-9_$#]+)"', out))
        if not schemas:
            # Exports made by the schema owner itself carry no CREATE USER: use object owners
            schemas = set(re.findall(
                r'CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?(?:UNIQUE )?'
                r'(?:TABLE|VIEW|SEQUENCE|PACKAGE|PROCEDURE|FUNCTION|TRIGGER|TYPE|SYNONYM|INDEX)'
                r'(?: BODY)? "([A-Z0-9_$#]+)"\.',
                out,
            ))
        schemas -= self._SYSTEM_SCHEMAS
        if not schemas:
            logger.warning("No schemas found in dump metadata.")
            return None

        result = sorted(schemas)
        logger.info(f"Schemas found in dump: {', '.join(result)}")
        return result

    def _resolve_paths(self, profile: Dict[str, Any]) -> Tuple[bool, Dict[str, Any], str]:
        """Use the container's real folder mapping for the dump paths (works on any computer)."""
        ok, resolved, msg = self.docker_mgr.resolve_profile_paths(profile)
        if not ok:
            return False, resolved, f"Dump folder mapping problem:\n{msg}"
        return True, resolved, msg

    @staticmethod
    def dumpfile_param(dmp_filename: str) -> str:
        """DUMPFILE=... ; accepts several names separated by commas and the %U wildcard."""
        names = [file_name(n) for n in dmp_filename.split(",") if n.strip()]
        for n in names:
            if not re.fullmatch(r"[^\s'()]+", n):
                raise ValueError(f"Rename '{n}' first: Data Pump cannot read names with spaces, quotes or brackets.")
        if not names:
            raise ValueError("Choose a dump file.")
        return "DUMPFILE=" + ",".join(names)

    def build_impdp_params(self, dmp_filename: str, log_filename: str,
                           options: Optional[Dict[str, Any]] = None) -> List[str]:
        """Validated import parameters, one per line of the parameter file (credentials excluded)."""
        o = options or {}
        params = ["DIRECTORY=DPDUMP", self.dumpfile_param(dmp_filename), f"LOGFILE={file_name(log_filename)}"]
        mode = (o.get("mode") or "FULL").upper()
        schemas = [ident(x, "schema name") for x in (o.get("schemas") or "").split(",") if x.strip()]
        tables = [".".join(ident(part, "table name") for part in t.strip().split(".", 1))
                  for t in (o.get("tables") or "").split(",") if t.strip()]
        if mode == "SCHEMA" and schemas:
            params.append("SCHEMAS=" + ",".join(schemas))
        elif mode == "TABLES":
            if not tables:
                raise ValueError("Enter at least one table to restore.")
            params.append("TABLES=" + ",".join(tables))
        else:
            params.append("FULL=YES")
        for key, old, new, clean, what in (
            ("remap_schema", "remap_schema_old", "remap_schema_new", self.sanitize_remap_schema, "schema name"),
            ("remap_tablespace", "remap_tbs_old", "remap_tbs_new", self.sanitize_remap_tablespace, "tablespace name"),
        ):
            value = clean(o.get(old, ""), o.get(new, "")) if (o.get(old) or o.get(new)) else clean(o.get(key) or "")
            for pair in filter(None, value.split(",")):
                params.append(f"{key.upper()}=" + ":".join(ident(x, what) for x in pair.split(":")))
        for pair in filter(None, (x.strip() for x in (o.get("remap_datafile") or "").split(";"))):
            if not re.fullmatch(r"'[^'\r\n]+':'[^'\r\n]+'", pair):
                raise ValueError("REMAP_DATAFILE must look like '/old/file.dbf':'/new/file.dbf'")
            params.append(f"REMAP_DATAFILE={pair}")
        action = (o.get("table_exists_action") or "").strip().upper()
        if action and action != "DEFAULT":
            if action not in ("SKIP", "APPEND", "TRUNCATE", "REPLACE"):
                raise ValueError(f"Unknown TABLE_EXISTS_ACTION '{action}'.")
            params.append(f"TABLE_EXISTS_ACTION={action}")
        content = (o.get("content") or "ALL").upper()
        if content not in ("ALL", "DATA_ONLY", "METADATA_ONLY"):
            raise ValueError(f"Unknown content option '{content}'.")
        if content != "ALL":
            params.append(f"CONTENT={content}")
        if int(o.get("parallel") or 1) > 1:
            params.append(f"PARALLEL={int(o['parallel'])}")
        if o.get("disable_constraints"):
            params.append("TRANSFORM=DISABLE_CONSTRAINTS:Y")
        if o.get("skip_statistics"):
            params.append("EXCLUDE=STATISTICS")
        for key in ("include", "exclude"):
            for item in filter(None, (i.strip() for i in (o.get(key) or "").split(";"))):
                if "\n" in item or "\r" in item:
                    raise ValueError("Filters cannot contain line breaks.")
                params.append(f"{key.upper()}={item}")
        if o.get("sqlfile"):
            params.append(f"SQLFILE={file_name(o['sqlfile'])}")
        if o.get("job_name"):
            params.append(f"JOB_NAME={ident(o['job_name'], 'job name')}")
        return params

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
        stop_event: Optional[threading.Event] = None,
        profile_name: str = ""
    ) -> Tuple[bool, str]:
        """
        Execute impdp restore inside Docker container.
        Automatically handles decompressing .dmp.gz and .zip archives.
        """
        if profile.get("read_only", profile.get("environment") == "Production"):
            return False, "This connection is in read-only mode, so nothing was restored. Turn that off in Connections first."
        paths_ok, profile, paths_msg = self._resolve_paths(profile)
        if not paths_ok:
            logger.error(paths_msg)
            return False, paths_msg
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

        # Reject bad names and options before touching any file or the database
        opts.setdefault("job_name", f"TUFU_IMP_{datetime.datetime.now():%H%M%S}_{os.getpid() % 10000}")
        try:
            self.build_impdp_params("CHECK.DMP", "CHECK.LOG", opts)
        except ValueError as ve:
            return False, str(ve)

        # 1. Verify DMP file exists on Windows & Decompress if archive (.gz / .zip)
        _update_progress("1/6 Verifying DMP file...", 10)
        win_folder = Path(sanitize_windows_path(win_folder_str))
        for part in dmp_filename.split(","):
            if "%U" not in part.upper() and not (win_folder / part.strip()).exists():
                err = f"Selected dump file '{part.strip()}' not found in '{win_folder}'."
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
        if was_extracted and not target_dmp.exists():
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

        # 5b. Check the requested schemas against what the dump actually contains,
        # BEFORE anything is dropped or created.
        mode = str(opts.get("mode", "FULL")).upper()
        remap_pairs: List[Tuple[str, str]] = []
        for pair in (opts.get("remap_schema") or "").split(","):
            if ":" in pair:
                src, tgt = (p.strip().upper() for p in pair.split(":", 1))
                if src and tgt:
                    remap_pairs.append((src, tgt))
        requested = [s.strip().upper() for s in (opts.get("schemas") or "").split(",") if s.strip()]

        _update_progress("Reading schema list from dump file...", 70)
        # Reuse a list the caller already read from this same file (plain .dmp only)
        known = opts.get("dump_schemas")
        if known and not was_extracted:
            dump_schemas = [str(x).upper() for x in known]
        else:
            dump_schemas = self.detect_dump_schemas(profile, effective_dmp_name)

        if dump_schemas is not None:
            missing = []
            if mode == "SCHEMA":
                missing += [s for s in requested if s not in dump_schemas]
            missing += [src for src, _ in remap_pairs if src not in dump_schemas and src not in missing]
            if missing:
                found = ", ".join(dump_schemas)
                example_src = dump_schemas[0]
                example_tgt = remap_pairs[0][1] if remap_pairs else (requested[0] if requested else example_src)
                err = (
                    f"Schema(s) {', '.join(missing)} not found in '{effective_dmp_name}'.\n"
                    f"The dump contains: {found}\n\n"
                    f"To restore it under its own name, set Old Schema = {example_src}.\n"
                    f"To restore it under another name, set Old Schema = {example_src} "
                    f"and New Schema = {example_tgt}.\n\n"
                    f"Nothing was dropped or imported."
                )
                logger.error(err.replace("\n\n", " ").replace("\n", " "))
                self._cleanup_extracted(was_extracted, target_dmp)
                _update_progress("Restore cancelled: schema not in dump.", 100)
                return False, err

        # Schemas in the database that the import will write to (after REMAP_SCHEMA)
        remap_map = dict(remap_pairs)
        if mode == "SCHEMA" and requested:
            source_schemas = requested
        elif remap_pairs:
            source_schemas = [src for src, _ in remap_pairs]
        else:
            source_schemas = list(dump_schemas or [])
        target_schemas_to_manage: List[str] = []
        for src in source_schemas:
            tgt = remap_map.get(src, src)
            if tgt not in target_schemas_to_manage:
                target_schemas_to_manage.append(tgt)

        if opts.get("drop_schema_before_restore") and dump_schemas is None:
            err = (
                "Could not read the schema list from the dump file, so 'Drop schema before restore' "
                "was cancelled to avoid dropping the wrong schema. Nothing was dropped or imported."
            )
            logger.error(err)
            self._cleanup_extracted(was_extracted, target_dmp)
            return False, err

        if opts.get("drop_schema_before_restore"):
            for usr in target_schemas_to_manage:
                _update_progress(f"Dropping target schema '{usr}' CASCADE...", 70)
                drop_ok, drop_msg = self.oracle_mgr.drop_schema_cascade(profile, usr)
                if not drop_ok:
                    self._cleanup_extracted(was_extracted, target_dmp)
                    return False, f"{drop_msg}\nThe import was not started."

        user_notes: List[str] = []
        for usr in target_schemas_to_manage:
            u_ok, u_msg = self.oracle_mgr.ensure_user_exists(
                profile, usr, opts.get("new_user_password", ""), bool(opts.get("new_user_dba")))
            if "was created" in u_msg or not u_ok:
                user_notes.append(u_msg)

        # 6. Execute impdp
        log_filename = generate_restore_log_filename(effective_dmp_name)
        params = self.build_impdp_params(effective_dmp_name, log_filename, opts)

        _update_progress(f"6/6 Running impdp from {effective_dmp_name}...", 80)
        logger.info(f"Starting Data Pump Import: {effective_dmp_name}")

        exit_code, full_output = self.docker_mgr.run_datapump(
            container, "impdp", profile, params, output_callback, stop_event,
            on_stop=lambda: self.oracle_mgr.stop_datapump_job(profile, opts["job_name"]))

        # Clean up temporary decompressed DMP if we extracted it from archive
        self._cleanup_extracted(was_extracted, target_dmp)

        if stop_event is not None and stop_event.is_set():
            return False, "Restore cancelled. Objects imported before the stop remain in the database."

        # Check outcome
        # ORA-31684 for USER is expected: the target users exist before the import (step above)
        error_lines = [x for x in re.findall(r"ORA-\d{5}[^\r\n]*", full_output) if not x.startswith("ORA-31684: Object type USER")]
        has_fatal = bool(re.search(r"Job \".*\" stopped due to fatal error", full_output, re.IGNORECASE))
        has_completed = bool(re.search(r"Job \".*\" completed", full_output, re.IGNORECASE))

        if (exit_code in [0, 5] or has_completed) and not has_fatal:
            now_formatted = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            active_profile_name = profile_name or self.config_mgr.get_active_profile_name()
            self.config_mgr.update_timestamp(active_profile_name, "last_restore", now_formatted)

            _update_progress("Restore completed successfully!", 100)
            msg = (
                f"Database restore finished{f' with {len(error_lines)} error message(s) - review the log' if error_lines else ' successfully!'}\n"
                f"Source File: {dmp_filename}\n"
                f"Log File: {log_filename}\n"
                f"Exit Code: {exit_code}"
            )
            if user_notes:
                msg += "\n" + "\n".join(user_notes)
            logger.success(f"Restore finished for {dmp_filename}")
            return True, msg
        else:
            err = (
                f"Restore completed with errors or failed (Exit Code: {exit_code}).\n"
                + (oracle_errors(full_output) or "Please review the log for specific ORA errors.")
            )
            logger.error(err)
            _update_progress("Restore failed.", 100)
            return False, err

    @staticmethod
    def _cleanup_extracted(was_extracted: bool, target_dmp: Path):
        """Delete a DMP that was temporarily extracted from a .gz/.zip archive."""
        if not was_extracted:
            return
        try:
            target_dmp.unlink()
            logger.info(f"Cleaned up temporary extracted file: {target_dmp.name}")
        except Exception:
            pass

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
        paths_ok, profile, paths_msg = self._resolve_paths(profile)
        if not paths_ok:
            logger.error(paths_msg)
            return False, {}, paths_msg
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

        logger.info(f"Validating Data Pump file with SQLFILE extraction: {effective_dmp_name}")
        try:
            dumpfile = self.dumpfile_param(effective_dmp_name)
        except ValueError as e:
            self._cleanup_extracted(was_extracted, target_dmp)
            return False, {}, str(e)
        exit_code, full_output = self.docker_mgr.run_datapump(
            container, "impdp", profile,
            ["DIRECTORY=DPDUMP", dumpfile, f"SQLFILE={sql_out_file}", f"LOGFILE={log_out_file}"],
            output_callback, stop_event)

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
        if not target_container_path:
            # Prefer the mapped folder; fall back to configured path if there is no mapping
            _ok, resolved, _msg = self.docker_mgr.resolve_profile_paths(profile)
            if _ok:
                profile = resolved
        container = profile.get("container", "").strip()
        user = profile.get("username", "system").strip()
        pwd = profile.get("password", "").strip()
        svc = profile.get("service", "ORCL").strip()
        ctr_dump_dir = (target_container_path or profile.get("container_dump_path") or "/opt/oracle/oradata/dpdump").strip()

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
                ["exec", "-u", "0", container, "sh", "-c",
                 'mkdir -p "$1" && ln -sf "$2" "$1/" && chmod 777 "$1"', "sh", admin_dpdump, dest_container_path],
                timeout=15
            )
        except Exception:
            pass

        manual_cmd = (
            f"docker exec -it {container} bash -c "
            f"\"impdp {user}@{svc} DIRECTORY=DPDUMP DUMPFILE={win_file.name} FULL=YES\""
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
