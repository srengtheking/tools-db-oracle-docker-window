"""
Docker interaction and execution manager for Oracle Docker DB Tool.
Handles Docker daemon status, container inspection, mount validation, and safe command execution.
"""

import os
import re
import json
import uuid
import ntpath
import subprocess
import threading
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Callable
from app.logger import logger
from app.security.validate import ident
from app.utils import mask_password, sanitize_windows_path


def connect_string(profile: Dict[str, Any]) -> str:
    """user/"password"@service for SQL*Plus and Data Pump inside the container."""
    user = ident(profile.get("username") or "system", "username")
    pwd = profile.get("password", "")
    service = (profile.get("service") or "ORCL").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.$#:/-]+", service):
        raise ValueError(f"'{service}' is not a valid Oracle service name.")
    if re.search(r'["\r\n\x00]', pwd):
        raise ValueError('The Oracle password cannot contain " or line breaks.')
    return f'{user}/"{pwd}"@{service}'


class DockerManager:
    """
    Manages Docker CLI interactions, container state checks, and in-container command execution.
    """

    def __init__(self, docker_path: str = "docker"):
        self.docker_path = docker_path or "docker"

    def _get_subprocess_flags(self) -> int:
        """Prevent console window popups on Windows."""
        if os.name == "nt":
            return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return 0

    def run_docker_command(
        self,
        args: List[str],
        timeout: Optional[int] = 30,
        password_to_mask: Optional[str] = None
    ) -> Tuple[int, str, str]:
        """
        Run a synchronous docker command.
        Returns (exit_code, stdout, stderr).
        """
        cmd = [self.docker_path] + args
        cmd_str = " ".join(cmd)
        masked_cmd = mask_password(cmd_str, password_to_mask)
        logger.debug(f"Executing: {masked_cmd}")

        try:
            process = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=self._get_subprocess_flags()
            )
            return process.returncode, process.stdout.strip(), process.stderr.strip()
        except FileNotFoundError:
            msg = f"Docker executable '{self.docker_path}' not found. Please ensure Docker is installed and in PATH."
            logger.error(msg)
            return -1, "", msg
        except subprocess.TimeoutExpired:
            msg = f"Docker command timed out after {timeout} seconds: {masked_cmd}"
            logger.error(msg)
            return -2, "", msg
        except Exception as e:
            msg = f"Failed to execute Docker command: {e}"
            logger.error(msg)
            return -3, "", msg

    def check_docker_engine(self) -> Tuple[bool, str]:
        """
        Check if Docker daemon is running.
        Returns (is_running, version_or_error_message).
        """
        code, stdout, stderr = self.run_docker_command(["version", "--format", "{{.Server.Version}}"], timeout=10)
        if code == 0 and stdout:
            return True, f"Docker Engine is running (v{stdout})"
        
        # Fallback to general docker version
        code2, stdout2, stderr2 = self.run_docker_command(["version"], timeout=10)
        if code2 == 0:
            return True, "Docker is running."
        
        err = stderr or stderr2 or "Docker daemon is not responding. Please make sure Docker Desktop is running."
        return False, err

    def check_container_status(self, container_name: str) -> Tuple[str, str]:
        """
        Check the status of a specific container.
        Returns (status_enum, detailed_message).
        status_enum can be: 'running', 'exited', 'paused', 'not_found', 'error'
        """
        if not container_name:
            return "error", "No container name specified."

        code, stdout, stderr = self.run_docker_command(
            ["inspect", "-f", "{{.State.Status}}", container_name],
            timeout=10
        )

        if code == 0:
            status = stdout.strip().lower()
            return status, f"Container '{container_name}' is {status}."
        else:
            if "No such" in stderr or "Error: No such object" in stderr or code != 0:
                return "not_found", f"Container '{container_name}' not found."
            return "error", f"Error inspecting container: {stderr}"

    def inspect_container_mounts(self, container_name: str) -> Tuple[bool, List[Dict[str, Any]], str]:
        """
        Inspect container bind mounts and volumes.
        Returns (success, list_of_mounts, error_message).
        """
        code, stdout, stderr = self.run_docker_command(
            ["inspect", container_name],
            timeout=15
        )

        if code != 0:
            return False, [], stderr or "Failed to inspect container mounts."

        try:
            inspect_data = json.loads(stdout)
            if not inspect_data or not isinstance(inspect_data, list):
                return False, [], "Invalid inspect JSON format."
            
            mounts = inspect_data[0].get("Mounts", [])
            return True, mounts, ""
        except json.JSONDecodeError as e:
            return False, [], f"Failed to parse inspect output: {e}"

    # ------------------------------------------------------------------
    # Automatic Windows folder <-> container path resolution
    # ------------------------------------------------------------------
    @staticmethod
    def host_source_to_windows(src: str) -> str:
        """
        Convert a bind-mount Source as Docker reports it into a Windows path, or "" if it
        is not a Windows host path. Docker Desktop reports sources in several forms:
        'C:\\data', 'C:/data', '/run/desktop/mnt/host/c/data', '/host_mnt/c/data', '/mnt/c/data', '/c/data'.
        """
        s = (src or "").strip().replace("\\", "/")
        if re.match(r"^[a-zA-Z]:(/|$)", s):
            return ntpath.normpath(s)
        m = re.match(r"^(?:/run/desktop/mnt/host|/host_mnt|/mnt/host|/mnt|/mnt/wsl/docker-desktop-bind-mounts/[^/]+)?/([a-zA-Z])(/.*)?$", s)
        if m:
            return ntpath.normpath(f"{m.group(1).upper()}:{m.group(2) or '/'}")
        return ""

    @staticmethod
    def _win_key(path: str) -> str:
        return ntpath.normcase(ntpath.normpath(path)).rstrip("\\")

    def resolve_dump_mount(
        self,
        container_name: str,
        windows_path: str = ""
    ) -> Tuple[bool, Dict[str, str], str]:
        """
        Find where a Windows folder appears inside the container, using the container's bind mounts.
        - windows_path given: the mount that contains it (the deepest one) is used, sub-folders included.
        - windows_path empty: the only bind mount from a Windows drive is used (or the one whose
          container path looks like a dump folder).
        Returns (ok, {"windows_path", "container_path", "mount_source", "mount_destination"}, message).
        """
        ok, mounts, err = self.inspect_container_mounts(container_name)
        if not ok:
            return False, {}, f"Could not inspect container '{container_name}': {err}"

        binds = []
        for m in mounts:
            if m.get("Type") != "bind":
                continue
            win_src = self.host_source_to_windows(m.get("Source", ""))
            if win_src:
                binds.append((win_src, m.get("Destination", "").rstrip("/") or "/", m))

        if not binds:
            return False, {}, (
                f"Container '{container_name}' has no folder mapped from Windows.\n"
                f"Recreate it with a bind mount, for example:\n"
                f'  docker run ... -v "C:\\OracleDump:/opt/oracle/dpdump" ...'
            )

        win_clean = sanitize_windows_path(windows_path) if windows_path.strip() else ""
        chosen = None
        rel = ""
        if win_clean:
            key = self._win_key(win_clean)
            best_len = -1
            for win_src, dst, m in binds:
                src_key = self._win_key(win_src)
                if key == src_key or key.startswith(src_key + "\\"):
                    if len(src_key) > best_len:
                        best_len = len(src_key)
                        chosen = (win_src, dst, m)
                        rel = win_clean[len(ntpath.normpath(win_src).rstrip("\\")):].strip("\\/")
            if not chosen:
                mapped = "\n".join(f"  {w}  ->  {d}" for w, d, _ in binds)
                return False, {}, (
                    f"Windows folder '{win_clean}' is not mapped into container '{container_name}'.\n"
                    f"Folders mapped into the container:\n{mapped}\n\n"
                    f"Set the Windows Dump Folder in the profile to one of these (or a sub-folder)."
                )
        else:
            if len(binds) == 1:
                chosen = binds[0]
            else:
                dumpish = [b for b in binds if re.search(r"dump|dpdump|backup|export|import", b[1], re.I)]
                if len(dumpish) == 1:
                    chosen = dumpish[0]
            if not chosen:
                mapped = "\n".join(f"  {w}  ->  {d}" for w, d, _ in binds)
                return False, {}, (
                    f"Container '{container_name}' has several folders mapped from Windows:\n{mapped}\n\n"
                    f"Set the Windows Dump Folder in the profile to the one to use."
                )
            win_clean = ntpath.normpath(chosen[0])

        win_src, dst, _ = chosen
        ctr_path = dst if not rel else f"{dst.rstrip('/')}/{rel.replace(chr(92), '/')}"
        info = {
            "windows_path": win_clean,
            "container_path": ctr_path,
            "mount_source": win_src,
            "mount_destination": dst,
        }
        return True, info, f"'{win_clean}' is mapped to '{container_name}:{ctr_path}'."

    def verify_shared_folder(self, container_name: str, windows_path: str, container_path: str) -> Tuple[bool, str]:
        """
        Prove the mapping works: write a probe file on Windows and look for it inside the container.
        Also creates the folder inside the container if needed and checks it is writable there.
        """
        win_dir = Path(sanitize_windows_path(windows_path))
        try:
            win_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            return False, f"Cannot create Windows folder '{win_dir}': {e}"

        probe = f".oradbtool_probe_{uuid.uuid4().hex[:8]}"
        probe_win = win_dir / probe
        try:
            probe_win.write_text("probe", encoding="utf-8")
        except Exception as e:
            return False, f"Cannot write to Windows folder '{win_dir}': {e}"

        try:
            ctr_probe = f"{container_path.rstrip('/')}/{probe}"
            code, out, err = self.run_docker_command(
                ["exec", container_name, "sh", "-c",
                 'test -f "$1" && echo SEEN; test -w "$2" && echo WRITABLE', "sh", ctr_probe, container_path],
                timeout=20,
            )
        finally:
            try:
                probe_win.unlink()
            except Exception:
                pass

        if "SEEN" not in out:
            return False, (
                f"A file written to '{win_dir}' is not visible at '{container_name}:{container_path}'.\n"
                f"The folder mapping is not working. Check Docker Desktop file sharing for this drive."
            )
        if "WRITABLE" not in out:
            # Make the shared folder writable for the oracle user inside the container
            self.run_docker_command(["exec", "-u", "0", container_name, "chmod", "777", container_path], timeout=15)
            code, out, err = self.run_docker_command(
                ["exec", container_name, "sh", "-c", 'test -w "$1" && echo WRITABLE', "sh", container_path], timeout=15
            )
            if "WRITABLE" not in out:
                return False, f"Folder '{container_path}' is not writable inside container '{container_name}'."
        return True, "Shared folder verified (Windows -> container visible and writable)."

    def resolve_profile_paths(self, profile: Dict[str, Any], strict: bool = False) -> Tuple[bool, Dict[str, Any], str]:
        """
        Return a copy of the profile whose windows_dump_path / container_dump_path come from the
        container's actual folder mapping, so the tool works on any computer without editing paths.
        Falls back to the configured paths (with a warning) when nothing can be resolved.
        """
        resolved = dict(profile)
        container = profile.get("container", "").strip()
        win_cfg = profile.get("windows_dump_path", "").strip()
        ctr_cfg = profile.get("container_dump_path", "").strip()

        ok, info, msg = self.resolve_dump_mount(container, win_cfg)
        if not ok and win_cfg:
            # e.g. a profile copied from another computer: use the container's own mapping
            ok2, info2, _msg2 = self.resolve_dump_mount(container, "")
            if ok2:
                logger.warning(
                    f"Windows folder '{win_cfg}' is not mapped into '{container}'; "
                    f"using the mapped folder '{info2['windows_path']}' instead."
                )
                ok, info, msg = ok2, info2, _msg2
        if not ok:
            if win_cfg and ctr_cfg and not strict:
                logger.warning(f"{msg}\nUsing configured container path '{ctr_cfg}'.")
                return True, resolved, msg
            logger.error(msg)
            return False, resolved, msg

        if ctr_cfg and ctr_cfg.rstrip("/") != info["container_path"].rstrip("/"):
            logger.info(f"Container dump path auto-corrected: '{ctr_cfg}' -> '{info['container_path']}' (from folder mapping).")
        resolved["windows_dump_path"] = info["windows_path"]
        resolved["container_dump_path"] = info["container_path"]

        v_ok, v_msg = self.verify_shared_folder(container, info["windows_path"], info["container_path"])
        if not v_ok:
            logger.error(v_msg)
            return False, resolved, v_msg
        logger.info(msg)
        return True, resolved, msg

    def validate_mount_path(
        self,
        container_name: str,
        windows_path: str,
        container_path: str
    ) -> Tuple[str, str, List[Dict[str, str]]]:
        """
        Validate whether the configured Windows dump path maps to the container dump path.
        Returns (status_str ['OK', 'WARNING', 'ERROR'], explanation_message, mount_summary_list).
        """
        success, mounts, err = self.inspect_container_mounts(container_name)
        if not success:
            return "ERROR", f"Could not inspect container mounts: {err}", []

        win_norm = sanitize_windows_path(windows_path).lower().rstrip("\\/")
        ctr_norm = container_path.strip().lower().rstrip("\\/")

        mount_summary = []
        found_exact_or_parent = False
        exact_match = False
        details = []

        for m in mounts:
            src = m.get("Source", "")
            dst = m.get("Destination", "")
            m_type = m.get("Type", "")
            rw = m.get("RW", True)
            
            mount_summary.append({
                "type": m_type,
                "source": src,
                "destination": dst,
                "mode": "rw" if rw else "ro"
            })

            src_norm = sanitize_windows_path(src).lower().rstrip("\\/")
            dst_norm = dst.strip().lower().rstrip("\\/")

            # 1. Exact match
            if src_norm == win_norm and dst_norm == ctr_norm:
                exact_match = True
                found_exact_or_parent = True
                details.append(f"Exact mount found: '{src}' <-> '{dst}' ({'Read/Write' if rw else 'Read-Only'})")
                break

            # 2. Parent directory mount match
            # e.g., Host: D:\Oracle12cData, Container: /opt/oracle/oradata
            # And Dump: D:\Oracle12cData\dpdump -> /opt/oracle/oradata/dpdump
            if win_norm.startswith(src_norm) and ctr_norm.startswith(dst_norm):
                rel_win = os.path.relpath(win_norm, src_norm).replace("\\", "/").strip("./")
                rel_ctr = os.path.relpath(ctr_norm, dst_norm).replace("\\", "/").strip("./")
                if rel_win.lower() == rel_ctr.lower():
                    found_exact_or_parent = True
                    details.append(
                        f"Matching parent mount found:\n  Host Parent: '{src}'\n  Container Parent: '{dst}'\n  Subpath: '{rel_win}'"
                    )
                    break

        if exact_match or found_exact_or_parent:
            msg = "Mount mapping is valid.\n" + "\n".join(details)
            return "OK", msg, mount_summary
        else:
            warn_msg = (
                f"No matching mount detected between:\n"
                f"  Windows Path: '{windows_path}'\n"
                f"  Container Path: '{container_path}'\n\n"
                f"Note: If this container uses a Docker Volume or non-standard mount, "
                f"verify that files placed in '{windows_path}' are visible inside '{container_path}'."
            )
            return "WARNING", warn_msg, mount_summary

    def execute_in_container_stream(
        self,
        container_name: str,
        command_str: str,
        output_callback: Optional[Callable[[str], None]] = None,
        stop_event: Optional[threading.Event] = None,
        password_to_mask: Optional[str] = None
    ) -> Tuple[int, str]:
        """
        Execute a shell command inside the container using 'docker exec' with streaming output.
        Returns (exit_code, full_output_str).
        """
        # Execute via bash -lc to ensure proper oracle environment variables
        cmd = [
            self.docker_path, "exec", container_name,
            "bash", "-lc", command_str
        ]

        masked_cmd = mask_password(" ".join(cmd), password_to_mask)
        logger.info(f"Container Exec: {masked_cmd}")

        full_output_lines: List[str] = []

        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=self._get_subprocess_flags()
            )

            if process.stdout:
                for line in iter(process.stdout.readline, ""):
                    if stop_event and stop_event.is_set():
                        process.terminate()
                        logger.warning("Execution terminated by user.")
                        break

                    clean_line = line.rstrip("\r\n")
                    if clean_line:
                        masked_line = mask_password(clean_line, password_to_mask)
                        full_output_lines.append(masked_line)
                        if output_callback:
                            output_callback(masked_line)
                        else:
                            logger.info(masked_line)

                process.stdout.close()

            process.wait()
            exit_code = process.returncode
            return exit_code, "\n".join(full_output_lines)

        except FileNotFoundError:
            err = f"Docker executable '{self.docker_path}' not found."
            logger.error(err)
            if output_callback:
                output_callback(err)
            return -1, err
        except Exception as e:
            err = f"Exception executing container command: {e}"
            logger.error(err)
            if output_callback:
                output_callback(err)
            return -2, err

    # The parameter file is read from stdin into a private temp file inside the container, so the
    # password never appears in a process list and no user text is ever interpreted by a shell.
    _DATAPUMP_SCRIPT = (
        'umask 077; f=$(mktemp) || exit 90; trap \'rm -f "$f"\' EXIT; '
        'cat > "$f"; "$1" parfile="$f" 2>&1'
    )

    def run_datapump(
        self,
        container_name: str,
        tool: str,
        profile: Dict[str, Any],
        params: List[str],
        output_callback: Optional[Callable[[str], None]] = None,
        stop_event: Optional[threading.Event] = None,
        on_stop: Optional[Callable[[], None]] = None,
    ) -> Tuple[int, str]:
        """
        Run expdp/impdp in the container with a parameter file. Returns (exit_code, masked output).
        on_stop is called once when stop_event is set, to stop the job inside the database.
        """
        if tool not in ("expdp", "impdp"):
            raise ValueError(f"Unknown Data Pump tool: {tool}")
        for line in params:
            if "\n" in line or "\r" in line:
                raise ValueError("Data Pump parameters cannot contain line breaks.")
        pwd = profile.get("password", "")
        parfile = "\n".join([f"USERID={connect_string(profile)}"] + params) + "\n"
        cmd = [self.docker_path, "exec", "-i", container_name, "bash", "-lc",
               self._DATAPUMP_SCRIPT, "datapump", tool]
        logger.info(f"{tool} in '{container_name}': " + mask_password("  ".join(params), pwd))

        lines: List[str] = []
        try:
            process = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=self._get_subprocess_flags())
        except OSError as e:
            return -1, f"Cannot run Docker: {e}"

        finished = threading.Event()

        def _watch():
            while not finished.wait(0.3):
                if stop_event is not None and stop_event.is_set():
                    logger.warning("Stopping the Data Pump job...")
                    if on_stop:
                        try:
                            on_stop()
                        except Exception as e:
                            logger.error(f"Could not stop the Data Pump job in the database: {e}")
                    if not finished.wait(30):
                        process.terminate()
                    return

        threading.Thread(target=_watch, daemon=True).start()
        try:
            process.stdin.write(parfile)
            process.stdin.close()
            for line in iter(process.stdout.readline, ""):
                clean = mask_password(line.rstrip("\r\n"), pwd)
                if clean:
                    lines.append(clean)
                    (output_callback or logger.info)(clean)
            process.stdout.close()
            process.wait()
        except OSError as e:
            lines.append(f"Lost contact with Docker: {e}")
            process.kill()
        finally:
            finished.set()
        return (process.returncode if process.returncode is not None else -2), "\n".join(lines)

    def execute_in_container_pipe(
        self,
        container_name: str,
        command_args: List[str],
        stdin_text: str = "",
        timeout: Optional[int] = 30,
        password_to_mask: Optional[str] = None
    ) -> Tuple[int, str, str]:
        """
        Execute command inside container using direct stdin piping (docker exec -i).
        Returns (exit_code, stdout, stderr).
        """
        cmd = [self.docker_path, "exec", "-i", container_name] + command_args
        masked_cmd = mask_password(" ".join(cmd), password_to_mask)
        logger.debug(f"Piped Container Exec: {masked_cmd}")

        try:
            process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=self._get_subprocess_flags()
            )

            stdout, stderr = process.communicate(input=stdin_text, timeout=timeout)
            exit_code = process.returncode
            return exit_code, stdout.strip(), stderr.strip()
        except subprocess.TimeoutExpired:
            process.kill()
            msg = f"Command timed out after {timeout} seconds."
            logger.error(msg)
            return -2, "", msg
        except Exception as e:
            msg = f"Failed to execute piped command: {e}"
            logger.error(msg)
            return -3, "", msg

    def copy_to_container(
        self,
        windows_file_path: str,
        container_name: str,
        container_target_path: str,
        timeout: Optional[int] = 300
    ) -> Tuple[bool, str]:
        """
        Copy a file or directory from Windows host into a Docker container via 'docker cp'
        with pre-cleaning and an automatic streaming fallback (via piped stdin) to handle permission/mount errors.
        """
        clean_win_path = sanitize_windows_path(windows_file_path)
        if not os.path.exists(clean_win_path):
            err = f"Local Windows file '{clean_win_path}' does not exist."
            logger.error(err)
            return False, err

        file_name = Path(clean_win_path).name
        # If container_target_path ends with the file name or is a specific file, get parent dir
        norm_ctr_path = container_target_path.replace("\\", "/").rstrip("/")
        if norm_ctr_path.endswith(f"/{file_name}"):
            target_dir = os.path.dirname(norm_ctr_path)
            target_file = norm_ctr_path
        elif norm_ctr_path.endswith(".dmp") or norm_ctr_path.endswith(".gz") or norm_ctr_path.endswith(".zip"):
            target_dir = os.path.dirname(norm_ctr_path)
            target_file = norm_ctr_path
        else:
            target_dir = norm_ctr_path
            target_file = f"{norm_ctr_path}/{file_name}"

        # 1. Pre-create target directory and remove existing file with root privileges (UID 0)
        try:
            self.run_docker_command(
                ["exec", "-u", "0", container_name, "sh", "-c",
                 'mkdir -p "$1" && chmod 777 "$1" && rm -f "$2"', "sh", target_dir, target_file],
                timeout=15
            )
        except Exception:
            pass

        # 2. Try standard 'docker cp'
        container_dest = f"{container_name}:{target_file}"
        logger.info(f"Copying file to Docker container: '{clean_win_path}' -> '{container_dest}'...")

        code, stdout, stderr = self.run_docker_command(
            ["cp", clean_win_path, container_dest],
            timeout=timeout
        )

        if code == 0:
            msg = f"Successfully copied '{file_name}' to '{container_name}:{target_file}'"
            logger.success(msg)
            # Ensure permissions
            try:
                self.run_docker_command(
                    ["exec", "-u", "0", container_name, "chmod", "777", target_file],
                    timeout=15
                )
            except Exception:
                pass
            return True, msg

        # 3. Fallback: If 'docker cp' fails (e.g. Permission Denied / RemoveAll / Windows Mount locks),
        # stream file directly into the container with root privileges!
        logger.warning(f"Standard 'docker cp' failed ({stderr or stdout}). Attempting root stream copy fallback...")
        try:
            cmd = [
                self.docker_path, "exec", "-i", "-u", "0", container_name,
                "sh", "-c", 'cat > "$1" && chmod 777 "$1"', "sh", target_file
            ]

            with open(clean_win_path, "rb") as f_src:
                process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=self._get_subprocess_flags()
                )
                chunk_size = 4 * 1024 * 1024  # 4 MB chunks
                while True:
                    chunk = f_src.read(chunk_size)
                    if not chunk:
                        break
                    process.stdin.write(chunk)

                process.stdin.close()
                stdout_pipe, stderr_pipe = process.communicate(timeout=timeout)

                if process.returncode == 0:
                    msg = f"Successfully copied '{file_name}' to '{container_name}:{target_file}' (via stream)"
                    logger.success(msg)
                    return True, msg
                else:
                    err_detail = stderr_pipe.decode("utf-8", "replace") if stderr_pipe else stdout_pipe.decode("utf-8", "replace")
                    err = f"Stream copy fallback failed: {err_detail}"
                    logger.error(err)
                    return False, err
        except Exception as e:
            err = f"Failed to copy file to container: {stderr or str(e)}"
            logger.error(err)
            return False, err

    def copy_from_container(
        self,
        container_name: str,
        container_source_path: str,
        windows_target_path: str,
        timeout: Optional[int] = 300
    ) -> Tuple[bool, str]:
        """
        Copy a file or directory from inside a Docker container to Windows host via 'docker cp'.
        Returns (success, message).
        """
        clean_win_path = sanitize_windows_path(windows_target_path)
        container_src = f"{container_name}:{container_source_path}"
        logger.info(f"Copying file from Docker container: '{container_src}' -> '{clean_win_path}'...")

        code, stdout, stderr = self.run_docker_command(
            ["cp", container_src, clean_win_path],
            timeout=timeout
        )

        if code == 0:
            msg = f"Successfully copied from '{container_src}' to '{clean_win_path}'"
            logger.success(msg)
            return True, msg
        else:
            err = f"Failed to copy from container: {stderr or stdout}"
            logger.error(err)
            return False, err


