"""Shared by the tests. Import this before anything from app: it keeps tests away from the real settings."""

import atexit
import os
import shutil
import sys
import tempfile

ROOT = tempfile.mkdtemp(prefix="tufu-tests-")
os.environ["TUFU_DATA_DIR"] = os.path.join(ROOT, "data")
os.environ["TUFU_MEMORY_CREDENTIALS"] = "1"      # never the real Windows Credential Manager
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
atexit.register(shutil.rmtree, ROOT, ignore_errors=True)

from app.services.docker_service import DockerService  # noqa: E402

IGNORES_CASE = os.name == "nt" or sys.platform == "darwin"      # /Data and /data are one folder


def make_link(target, link):
    """A junction on Windows, which needs no special rights, or a symbolic link."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link)


class FakeDocker(DockerService):
    """Answers Docker commands from a list of (start of the command, exit code, output) and records every call."""

    def __init__(self, answers=()):
        super().__init__("docker")
        self.answers, self.calls, self.boxes, self.known_images = list(answers), [], [], ["hunsreng/oracle12c:tufu"]

    def run_docker_command(self, args, *a, **kw):
        self.calls.append(list(args))
        for start, code, out in self.answers:
            if args[:len(start)] == list(start):
                return code, out, "" if code == 0 else out
        return 0, "", ""

    def engine_info(self):
        return {"running": True, "version": "29", "os_type": "linux", "cpus": 8, "memory": 10 * 1024 ** 3, "error": "", "os": "Docker Desktop", "root": ""}

    def containers(self):
        return self.boxes

    def image_exists(self, ref):
        return ref in self.known_images
