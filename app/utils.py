"""
Utility functions for Oracle Docker DB Tool.
Provides path normalization, password masking, formatting, and platform helpers.
"""

import os
import sys
import re
import datetime
from pathlib import Path
from typing import Optional, Union


def get_base_dir() -> Path:
    """
    Get the base directory of the application.
    Works for both source execution and PyInstaller frozen executable.
    """
    if getattr(sys, "frozen", False):
        # Running as compiled PyInstaller executable
        return Path(sys.executable).parent.resolve()
    else:
        # Running from source code
        return Path(__file__).resolve().parent.parent


def get_resource_dir() -> Path:
    """
    Get the resource directory (where bundled assets/templates are located).
    For PyInstaller --onefile mode, returns _MEIPASS if present.
    """
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return get_base_dir()


def mask_password(text: str, password: Optional[str] = None) -> str:
    """
    Mask passwords in command strings, SQL, and log output.
    Replaces credentials in forms like:
      - system/password@ORCL -> system/********@ORCL
      - user/pass -> user/********
      - IDENTIFIED BY password -> IDENTIFIED BY ********
    """
    if not text:
        return text

    # Regex replacement for sqlplus / expdp / impdp style user/pass[@service]
    def _sub_conn(match):
        user = match.group(1)
        suffix = match.group(3) or ""
        return f"{user}/********{suffix}"

    # Quoted password: user/"p@ss"@service
    text = re.sub(r'(?<![/\w])([a-zA-Z][\w$#]*)/"[^"\r\n]*"', r"\1/********", text)

    # Printed by the official Oracle image while it creates a database
    text = re.sub(r"(ORACLE PASSWORD FOR [^:\r\n]*:\s*)\S+", r"\1********", text, flags=re.IGNORECASE)

    # Match user/pass@conn. The @service part is required so that ordinary text
    # such as "1/6 Verifying" or "/opt/oracle/oradata" is not masked.
    text = re.sub(
        r"(?<![/\w])([a-zA-Z][a-zA-Z0-9_\$#]*)/([^@\s\"'\\/]+)(@[a-zA-Z0-9_\.\-\:\/]+)",
        _sub_conn,
        text,
        flags=re.IGNORECASE,
    )
    # Match user/pass as sysdba (no service)
    text = re.sub(
        r"(?<![/\w])([a-zA-Z][a-zA-Z0-9_\$#]*)/([^@\s\"'\\/]+)(\s+as\s+sys\w+)",
        _sub_conn,
        text,
        flags=re.IGNORECASE,
    )

    # Match IDENTIFIED BY <pwd>
    text = re.sub(
        r"(IDENTIFIED\s+BY\s+)(\"[^\"]*\"|'[^']*'|[^;\s\"']+)",
        r"\1********",
        text,
        flags=re.IGNORECASE,
    )

    # Match password=<pwd> or ORACLE_PWD=<pwd>
    text = re.sub(
        r"((?:password|passwd|oracle_pwd)\s*=\s*)(['\"]?[^\s\"']+['\"]?)",
        r"\1********",
        text,
        flags=re.IGNORECASE,
    )

    # Exact literal replacement only if password is at least 3 chars and not a system keyword
    if password and len(password.strip()) >= 3:
        clean_pwd = password.strip()
        reserved = ["oracle", "system", "sys", "docker", "admin", "dpdump", "true", "false"]
        if clean_pwd.lower() not in reserved:
            # Word boundary replacement
            escaped = re.escape(clean_pwd)
            text = re.sub(rf"(?<![a-zA-Z0-9_/]){escaped}(?![a-zA-Z0-9_/])", "********", text)

    return text



def oracle_errors(output: str, limit: int = 3) -> str:
    """The first Oracle error lines of a tool's output, so a failure message says what is wrong."""
    seen = []
    for line in re.findall(r"^\s*((?:ORA|UDE|UDI|LRM|SP2)-\d{4,5}: .+)$", output or "", re.M):
        if line.strip() not in seen:
            seen.append(line.strip()[:300])
    return "\n".join(seen[:limit])


def format_bytes(size_bytes: Union[int, float]) -> str:
    """
    Format a byte count into a human-readable string (KB, MB, GB).
    """
    if size_bytes is None or size_bytes < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size_bytes)
    unit_idx = 0
    while size >= 1024.0 and unit_idx < len(units) - 1:
        size /= 1024.0
        unit_idx += 1
    if unit_idx == 0:
        return f"{int(size)} {units[unit_idx]}"
    return f"{size:.2f} {units[unit_idx]}"


def format_timestamp(timestamp: Union[float, int, datetime.datetime, None]) -> str:
    """
    Format a timestamp or datetime object to standard YYYY-MM-DD HH:MM:SS string.
    """
    if timestamp is None:
        return "-"
    if isinstance(timestamp, (int, float)):
        try:
            dt = datetime.datetime.fromtimestamp(timestamp)
        except (ValueError, OSError):
            return "-"
    elif isinstance(timestamp, datetime.datetime):
        dt = timestamp
    else:
        return str(timestamp)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def sanitize_windows_path(path_str: str) -> str:
    """
    Sanitize and resolve a Windows path string.
    Strips surrounding quotes and expands environment variables.
    """
    if not path_str:
        return ""
    cleaned = path_str.strip().strip("'\"")
    cleaned = os.path.expandvars(cleaned)
    cleaned = os.path.expanduser(cleaned)
    return str(Path(cleaned).resolve()) if cleaned else ""


def generate_backup_filename(prefix: str = "ORACLE_BACKUP") -> tuple[str, str]:
    """
    Generate timestamped DMP and LOG filenames.
    Returns (dmp_filename, log_filename)
    e.g. ('ORACLE_BACKUP_20260819_153000.DMP', 'ORACLE_BACKUP_20260819_153000.LOG')
    """
    now = datetime.datetime.now()
    timestamp = now.strftime("%Y%m%d_%H%M%S")
    clean_prefix = re.sub(r"[^A-Za-z0-9_]", "_", prefix).upper()
    dmp_file = f"{clean_prefix}_{timestamp}.DMP"
    log_file = f"{clean_prefix}_{timestamp}.LOG"
    return dmp_file, log_file


def generate_restore_log_filename(dmp_filename: str) -> str:
    """
    Generate a timestamped restore log filename based on the DMP file name.
    """
    now = datetime.datetime.now()
    timestamp = now.strftime("%Y%m%d_%H%M%S")
    base_name = Path(dmp_filename).stem
    clean_base = re.sub(r"[^A-Za-z0-9_]", "_", base_name).upper()
    return f"RESTORE_{clean_base}_{timestamp}.LOG"
