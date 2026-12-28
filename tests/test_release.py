"""The version has one source, and the release files agree with it."""

import helpers  # first: isolates settings and credentials
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import main
from app import __version__
from app.services import scheduler

ROOT = Path(__file__).resolve().parent.parent


class TestRelease(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_version(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$")
        self.assertIn(__version__, self.read("CHANGELOG.md"))
        self.assertIn(__version__, self.read("README.md"))
        self.assertIn(__version__, self.read("docs/PROJECT_STATUS.md"))

    def test_upgrade_ids_never_change(self):
        self.assertIn("7C0F4B62-3B0E-4C53-9C5B-6E5B1C1C7A21", self.read("installer/TUFU-DB-Tools.iss"))
        self.assertIn('UpgradeCode="3F1D9E0B-5C1C-4F0B-9A43-0C6B8B0F2D54"', self.read("installer/TUFU-DB-Tools.wxs"))

    def test_installers_do_not_touch_user_data(self):
        for name in ("installer/TUFU-DB-Tools.iss", "installer/TUFU-DB-Tools.wxs"):
            text = self.read(name)
            self.assertNotIn("[UninstallDelete]", text)
            self.assertNotRegex(text, r"(?i)certutil|\\Root\b.*cert|\.pfx")

    def test_pinned_requirements_cover_the_program(self):
        lock = self.read("requirements-lock.txt").lower()
        for name in re.findall(r"(?m)^([A-Za-z0-9_-]+)>=", self.read("requirements.txt")):
            self.assertIn(name.lower() + "==", lock)

    def test_workflows(self):
        ci, release = self.read(".github/workflows/ci.yml"), self.read(".github/workflows/release.yml")
        self.assertNotRegex(ci, r"\$\{\{\s*secrets")
        self.assertNotIn("write", re.sub(r"#.*", "", ci))
        self.assertIn("--draft", release)
        for text in (ci, release):
            for use in re.findall(r"uses: (\S+)", text):
                self.assertRegex(use, r"@[0-9a-f]{40}$")

    def test_no_secrets_in_the_repository(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_secrets.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_uninstall_removes_only_its_own_tasks(self):
        tasks = {"mine": {"program": f'"{sys.executable}"'}, "other": {"program": "C:\\elsewhere\\TUFU-DB-Tools.exe"}}
        with mock.patch.object(scheduler, "windows_tasks", return_value=tasks), mock.patch.object(scheduler, "unregister") as u:
            self.assertEqual(main.release_schedules(), 0)
        u.assert_called_once_with("mine")


if __name__ == "__main__":
    unittest.main()
