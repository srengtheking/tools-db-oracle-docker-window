"""
Docker interaction and execution manager for Oracle Docker DB Tool.
Handles Docker daemon status, container inspection, mount validation, and safe command execution.
"""

import os
import json
import subprocess
import threading
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Callable
from app.logger import logger
from app.utils import mask_password, sanitize_windows_path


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
                ["exec", "-u", "0", container_name, "sh", "-c", f"mkdir -p '{target_dir}' && chmod 777 '{target_dir}' && rm -f '{target_file}'"],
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
                "sh", "-c", f"cat > '{target_file}' && chmod 777 '{target_file}'"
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


