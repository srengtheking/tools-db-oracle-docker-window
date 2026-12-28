"""
Oracle Database interaction manager for Oracle Docker DB Tool.
Executes SQL*Plus inside the Docker container to test connectivity, query database state,
and manage Oracle DIRECTORY objects for Data Pump.
"""

import re
from typing import Dict, Any, Tuple, Optional
from app.docker_manager import DockerManager, connect_string
from app.logger import logger
from app.security.validate import generate_password, ident, oracle_password


class OracleManager:
    """
    Manages Oracle operations executed through sqlplus inside the container.
    """

    def __init__(self, docker_manager: DockerManager):
        self.docker_mgr = docker_manager

    def run_sqlplus_command(
        self,
        profile: Dict[str, Any],
        sql_statement: str,
        as_sysdba: bool = False,
        timeout: int = 45
    ) -> Tuple[int, str, str]:
        """
        Execute a SQL statement inside the container via sqlplus using direct stdin piping.
        Returns (exit_code, output_text, error_message).
        """
        container = profile.get("container", "").strip()
        if not container:
            return -1, "", "Container name is empty."

        try:
            conn_str = connect_string(profile)
        except ValueError as e:
            return -1, "", str(e)
        if as_sysdba:
            conn_str += " as sysdba"

        # CONNECT goes through stdin so the password is not visible in any process list.
        formatted_sql = f"""
SET DEFINE OFF
SET PAGESIZE 500
SET LINESIZE 500
SET FEEDBACK OFF
WHENEVER SQLERROR EXIT 1
CONNECT {conn_str}
WHENEVER SQLERROR CONTINUE
{sql_statement.strip()}
EXIT;
"""
        code, stdout, stderr = self.docker_mgr.execute_in_container_pipe(
            container_name=container,
            command_args=["bash", "-lc", "exec sqlplus -s /nolog"],
            stdin_text=formatted_sql,
            timeout=timeout,
            password_to_mask=profile.get("password")
        )

        output = stdout or stderr

        # Check for common Oracle error prefixes in output
        ora_errors = re.findall(r"(ORA-\d{5}:[^\n\r]+)", output, flags=re.IGNORECASE)
        sp2_errors = re.findall(r"(SP2-\d{4}:[^\n\r]+)", output, flags=re.IGNORECASE)

        if ora_errors or sp2_errors:
            err_summary = "\n".join(ora_errors + sp2_errors)
            return 1, output, err_summary

        return code, output, ""


    def test_oracle_connection(self, profile: Dict[str, Any]) -> Tuple[bool, Dict[str, str], str]:
        """
        Test Oracle database connection and check open mode.
        Executes: SELECT name, open_mode FROM v$database;
        Returns (success, db_info_dict {'name': ..., 'open_mode': ...}, message).
        """
        container = profile.get("container", "").strip()
        status, msg = self.docker_mgr.check_container_status(container)
        if status != "running":
            return False, {}, f"Container '{container}' is not running ({status})."

        sql = "SELECT name || '|' || open_mode FROM v$database;"
        code, output, err = self.run_sqlplus_command(profile, sql)

        if code != 0 or err:
            err_msg = f"Oracle Connection Failed:\n{err or output}"
            if re.search(r"ORA-12514|ORA-12154|ORA-12505|ORA-12545|timed out", err or output, re.IGNORECASE):
                services = self.list_listener_services(container)
                if services:
                    err_msg += (
                        f"\n\nThe service name '{profile.get('service', '')}' is not known to this container.\n"
                        f"Services available: {', '.join(services)}\n"
                        f"Set one of these as the Service in the profile."
                    )
            return False, {}, err_msg

        # Parse output for DB Name | Open Mode
        db_name = "UNKNOWN"
        open_mode = "UNKNOWN"
        for line in output.splitlines():
            line = line.strip()
            if "|" in line and not line.startswith("-") and not line.startswith("SQL>") and "NAME" not in line.upper():
                parts = line.split("|")
                if len(parts) >= 2:
                    db_name = parts[0].strip()
                    open_mode = parts[1].strip()
                    break

        if db_name != "UNKNOWN":
            info = {
                "name": db_name,
                "open_mode": open_mode,
                "service": profile.get("service", ""),
                "port": str(profile.get("port", 1521)),
                "username": profile.get("username", "")
            }
            return True, info, f"Connected to Oracle DB '{db_name}' (Status: {open_mode})"

        # If SELECT v$database failed, test standard SELECT 1 FROM DUAL
        fallback_sql = "SELECT 'CONNECTED_OK' FROM dual;"
        fb_code, fb_out, fb_err = self.run_sqlplus_command(profile, fallback_sql)
        if fb_code == 0 and "CONNECTED_OK" in fb_out:
            info = {
                "name": profile.get("service", "ORCL"),
                "open_mode": "CONNECTED",
                "service": profile.get("service", ""),
                "port": str(profile.get("port", 1521)),
                "username": profile.get("username", "")
            }
            return True, info, "Connected to Oracle Database successfully."

        return False, {}, f"Unable to parse database status:\n{output}"

    def list_listener_services(self, container: str) -> list:
        """Service names registered with the listener inside the container (for helpful errors)."""
        code, out, _err = self.docker_mgr.run_docker_command(
            ["exec", container, "bash", "-lc", "lsnrctl status"], timeout=30
        )
        if code != 0 or not out:
            return []
        names = re.findall(r'Service "([^"]+)" has', out)
        skip = ("XDB", "PLSEXTPROC", "CLRExtProc")
        result = []
        for n in names:
            if any(n.upper().endswith(s.upper()) for s in skip) or re.fullmatch(r"[0-9a-fA-F]{32}", n.split(".")[0]):
                continue
            if n not in result:
                result.append(n)
        return result

    def ensure_oracle_directory(
        self,
        profile: Dict[str, Any],
        directory_name: str = "DPDUMP"
    ) -> Tuple[bool, str]:
        """
        Verify and create Oracle DIRECTORY objects (both custom DPDUMP and standard DATA_PUMP_DIR)
        pointing to the container dump path.
        """
        container_dump_path = (profile.get("container_dump_path") or "").strip()
        if not container_dump_path:
            msg = (
                "Container dump folder is unknown. Map a Windows folder into the container "
                "(docker run -v \"C:\\OracleDump:/opt/oracle/dpdump\") and click Auto-detect in the profile."
            )
            logger.error(msg)
            return False, msg
        username = ident(profile.get("username", "system"), "username")
        dir_name = ident(directory_name, "directory name")
        safe_path = container_dump_path.replace("'", "''")

        # The primary directory (DPDUMP) is required: impdp/expdp reference it.
        # DATA_PUMP_DIR is Oracle-maintained; inside a pluggable database (PDB) it is a
        # common object and CREATE OR REPLACE raises ORA-65040, so it is best-effort only.
        # Each directory is skipped when it already points at the right path.
        grant_needed = "FALSE" if username in ("SYSTEM", "SYS") else "TRUE"
        plsql = f"""
SET SERVEROUTPUT ON
DECLARE
  PROCEDURE ensure_dir(p_name VARCHAR2, p_required BOOLEAN) IS
    v_path VARCHAR2(4000);
  BEGIN
    BEGIN
      SELECT directory_path INTO v_path FROM all_directories WHERE directory_name = p_name;
    EXCEPTION WHEN NO_DATA_FOUND THEN v_path := NULL;
    END;
    IF v_path IS NULL OR RTRIM(v_path, '/') <> RTRIM('{safe_path}', '/') THEN
      BEGIN
        EXECUTE IMMEDIATE 'CREATE OR REPLACE DIRECTORY ' || p_name || ' AS ''{safe_path.replace("'", "''")}''';
        DBMS_OUTPUT.PUT_LINE('DIR_CREATED:' || p_name);
      EXCEPTION WHEN OTHERS THEN
        IF p_required THEN RAISE; END IF;
        -- Report the code without the 'ORA-' prefix so the caller doesn't treat it as a failure
        DBMS_OUTPUT.PUT_LINE('DIR_SKIPPED:' || p_name || ' (Oracle error ' || ABS(SQLCODE) || ')');
        RETURN;
      END;
    ELSE
      DBMS_OUTPUT.PUT_LINE('DIR_OK:' || p_name);
    END IF;
    IF {grant_needed} THEN
      BEGIN
        EXECUTE IMMEDIATE 'GRANT READ, WRITE ON DIRECTORY ' || p_name || ' TO {username}';
      EXCEPTION WHEN OTHERS THEN
        IF p_required THEN RAISE; END IF;
      END;
    END IF;
  END;
BEGIN
  ensure_dir('{dir_name}', TRUE);
  IF '{dir_name}' <> 'DATA_PUMP_DIR' THEN
    ensure_dir('DATA_PUMP_DIR', FALSE);
  END IF;
END;
/
"""
        logger.info(f"Ensuring Oracle DIRECTORY {dir_name} -> '{container_dump_path}'...")
        code, out, err = self.run_sqlplus_command(profile, plsql)

        if code != 0 or err:
            detail = err or out
            hint = ""
            if "ORA-65040" in detail:
                hint = (
                    "\nHint: you are connected to a pluggable database and the directory exists as a "
                    "common object in CDB$ROOT. Drop it from the root container or use a different directory name."
                )
            elif "ORA-01031" in detail:
                hint = "\nHint: the user lacks CREATE ANY DIRECTORY privilege. Connect as SYSTEM or grant it."
            err_msg = f"Failed to create Oracle DIRECTORY {dir_name}: {detail}{hint}"
            logger.error(err_msg)
            return False, err_msg

        for line in out.splitlines():
            if line.startswith("DIR_SKIPPED:"):
                logger.warning(
                    f"Skipped optional directory ({line[len('DIR_SKIPPED:'):].strip()}). "
                    f"This is expected in a pluggable database and does not affect the restore."
                )

        logger.success(f"Oracle DIRECTORY {dir_name} configured successfully.")
        return True, f"Oracle DIRECTORY {dir_name} set to '{container_dump_path}'."

    def get_directory_path(self, profile: Dict[str, Any], directory_name: str = "DPDUMP") -> Optional[str]:
        """Return the filesystem path an Oracle DIRECTORY object points to, or None."""
        sql = (
            "SET HEADING OFF\n"
            f"SELECT 'DIRPATH=' || directory_path FROM all_directories "
            f"WHERE directory_name = '{directory_name.strip().upper()}';"
        )
        code, out, err = self.run_sqlplus_command(profile, sql)
        if code != 0 or err:
            return None
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("DIRPATH="):
                return line[len("DIRPATH="):].strip() or None
        return None

    def stop_datapump_job(self, profile: Dict[str, Any], job_name: str) -> Tuple[bool, str]:
        """Stop a running Data Pump job inside the database and drop its master table."""
        job, owner = ident(job_name, "job name"), ident(profile.get("username", "system"), "username")
        code, out, err = self.run_sqlplus_command(profile, f"""
DECLARE h NUMBER;
BEGIN
  h := DBMS_DATAPUMP.ATTACH('{job}', '{owner}');
  DBMS_DATAPUMP.STOP_JOB(h, 1, 0);
END;
/
""", timeout=60)
        return code == 0 and not err, err or out

    def user_exists(self, profile: Dict[str, Any], username: str) -> Optional[bool]:
        """True/False, or None when the check itself failed."""
        user = ident(username, "username")
        code, out, err = self.run_sqlplus_command(
            profile, f"SET HEADING OFF\nSELECT 'USERCOUNT=' || COUNT(*) FROM all_users WHERE username = '{user}';")
        m = re.search(r"USERCOUNT=(\d+)", out or "")
        return None if (code != 0 or err or not m) else m.group(1) != "0"

    def ensure_user_exists(self, profile: Dict[str, Any], username: str,
                           password: str = "", grant_dba: bool = False) -> Tuple[bool, str]:
        """
        Verify and pre-create schema user in Oracle if it doesn't already exist.
        Handles multitenant CDB$ROOT container local users via _ORACLE_SCRIPT=true.

        A new user gets the given password (a random one if empty) and only CONNECT, RESOURCE and
        tablespace quota. DBA is granted only when grant_dba is set.
        """
        if not username or username.upper() in ["SYSTEM", "SYS"]:
            return True, "Default administrative user exists."

        clean_user = ident(username, "username")
        exists = self.user_exists(profile, clean_user)
        if exists:
            return True, f"Schema user '{clean_user}' already exists."
        random_password = not password
        password = oracle_password(password or generate_password())
        logger.register_secret(password)
        roles = "CONNECT, RESOURCE, DBA, UNLIMITED TABLESPACE" if grant_dba else "CONNECT, RESOURCE, UNLIMITED TABLESPACE"
        pwd_sql = password.replace("'", "''")
        sql = f"""
DECLARE
  v_cnt NUMBER;
BEGIN
  -- Only needed in CDB$ROOT; in a PDB it would mark users as Oracle-maintained
  -- (which makes Data Pump skip them). CON_NAME does not exist before 12c.
  BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') = 'CDB$ROOT' THEN
      EXECUTE IMMEDIATE 'ALTER SESSION SET "_ORACLE_SCRIPT"=true';
    END IF;
  EXCEPTION WHEN OTHERS THEN NULL;
  END;
  SELECT COUNT(*) INTO v_cnt FROM all_users WHERE username = '{clean_user}';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE USER {clean_user} IDENTIFIED BY "{pwd_sql}" DEFAULT TABLESPACE USERS TEMPORARY TABLESPACE TEMP';
    EXECUTE IMMEDIATE 'GRANT {roles} TO {clean_user}';
  END IF;
END;
/
"""
        logger.info(f"Ensuring target schema user '{clean_user}' exists in Oracle...")
        code, out, err = self.run_sqlplus_command(profile, sql)
        if code != 0 and "ORA-" in err and "already exists" not in err.lower():
            logger.warning(f"User check warning for {clean_user}: {err or out}")
            return False, err or out

        logger.success(f"Schema user '{clean_user}' is ready.")
        note = (" with a random password - set your own in Users and Schemas before logging in"
                if random_password else " with the password you gave")
        return True, f"Schema user '{clean_user}' was created{note}{', with the DBA role' if grant_dba else ', without the DBA role'}."

    def drop_schema_cascade(self, profile: Dict[str, Any], username: str) -> Tuple[bool, str]:
        """
        Drop an Oracle schema completely (CASCADE), terminating active sessions first.
        """
        if not username or username.upper() in ["SYSTEM", "SYS", "PUBLIC", "OUTLN", "CTXSYS", "MDSYS", "DVSYS"]:
            return False, f"Cannot drop critical system schema '{username}'."
        if profile.get("read_only", profile.get("environment") == "Production"):
            return False, "This connection is in read-only mode, so nothing was dropped."

        clean_user = ident(username, "username")
        sql = f"""
DECLARE
  v_cnt NUMBER;
BEGIN
  -- Only needed in CDB$ROOT; in a PDB it would mark users as Oracle-maintained
  -- (which makes Data Pump skip them). CON_NAME does not exist before 12c.
  BEGIN
    IF SYS_CONTEXT('USERENV', 'CON_NAME') = 'CDB$ROOT' THEN
      EXECUTE IMMEDIATE 'ALTER SESSION SET "_ORACLE_SCRIPT"=true';
    END IF;
  EXCEPTION WHEN OTHERS THEN NULL;
  END;
  SELECT COUNT(*) INTO v_cnt FROM all_users WHERE username = '{clean_user}';
  IF v_cnt > 0 THEN
    -- Kill any active sessions connected to the schema
    FOR s IN (SELECT sid, serial# FROM v$session WHERE username = '{clean_user}') LOOP
      BEGIN
        EXECUTE IMMEDIATE 'ALTER SYSTEM KILL SESSION ''' || s.sid || ',' || s.serial# || ''' IMMEDIATE';
      EXCEPTION WHEN OTHERS THEN NULL;
      END;
    END LOOP;
    -- Drop user cascade
    EXECUTE IMMEDIATE 'DROP USER {clean_user} CASCADE';
  END IF;
END;
/
"""
        logger.info(f"Dropping schema '{clean_user}' CASCADE in Oracle...")
        code, out, err = self.run_sqlplus_command(profile, sql)
        if code != 0 and err and "ORA-" in err:
            err_msg = f"Failed to drop schema '{clean_user}': {err or out}"
            logger.error(err_msg)
            return False, err_msg

        logger.success(f"Schema '{clean_user}' dropped successfully (CASCADE).")
        return True, f"Schema '{clean_user}' has been dropped successfully."



