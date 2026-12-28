"""The version has one source, and the release files agree with it."""

import helpers  # first: isolates settings and credentials
import importlib.util
import re
import struct
import subprocess
import sys
import tempfile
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

    def test_release_candidates_replace_each_other(self):
        self.assertIn('AllowSameVersionUpgrades="yes"', self.read("installer/TUFU-DB-Tools.wxs"))

    def test_installers_do_not_touch_user_data(self):
        for name in ("installer/TUFU-DB-Tools.iss", "installer/TUFU-DB-Tools.wxs"):
            text = self.read(name)
            self.assertNotIn("[UninstallDelete]", text)
            self.assertNotRegex(text, r"(?i)certutil|\\Root\b.*cert|\.pfx")

    def test_pinned_requirements_cover_the_program(self):
        locks = [self.read(n).lower() for n in ("requirements-lock.txt", "requirements-lock-macos.txt")]
        for name in re.findall(r"(?m)^([A-Za-z0-9_-]+)>=", self.read("requirements.txt")):
            for lock in locks:
                self.assertIn(name.lower() + "==", lock)
        windows, mac = (dict(re.findall(r"(?m)^([\w-]+)==(\S+)$", x)) for x in locks)
        self.assertEqual({k: v for k, v in windows.items() if k in mac}, {k: v for k, v in mac.items() if k in windows})   # the same versions

    def test_workflows(self):
        ci, release, pages = (self.read(f".github/workflows/{n}.yml") for n in ("ci", "release", "pages"))
        self.assertNotRegex(ci + pages, r"\$\{\{\s*secrets")
        self.assertNotIn("write", re.sub(r"#.*", "", ci))
        self.assertIn("--draft", release)
        self.assertEqual(release.count("contents: write"), 1)
        # Only a person publishes the website
        self.assertRegex(pages, r"(?m)^on:\n  workflow_dispatch:\n\n")
        for text in (ci, release, pages):
            for use in re.findall(r"uses: (\S+)", text):
                self.assertRegex(use, r"@[0-9a-f]{40}$")
            for script in re.findall(r"run: \|?(.*(?:\n {10,}.*)*)", text):
                self.assertNotRegex(script, r"\$\{\{", "values of others must not become part of a script")

    def test_one_fingerprint_everywhere(self):
        mark = re.search(r'ReleaseThumbprint = "([0-9A-F]{40})"', self.read("scripts/common.ps1")).group(1)
        self.assertIn(mark, self.read("guide/en/signatures.md"))

    def test_mac_package(self):
        script, spec = self.read("scripts/build-macos.sh"), self.read("build/TUFU-DB-Tools.spec")
        self.assertNotRegex(script, r"spctl --(master|global)-disable|xattr -.*quarantine|sudo ")
        for part in ("bundle_identifier", "LSMinimumSystemVersion", '"guide"'):
            self.assertIn(part, spec)
        data = (ROOT / "assets" / "image" / "TUFU-DB-Tools.icns").read_bytes()
        self.assertEqual((data[:4], struct.unpack(">I", data[4:8])[0]), (b"icns", len(data)))
        at, kinds = 8, set()
        while at < len(data):
            size = struct.unpack(">I", data[at + 4:at + 8])[0]
            self.assertEqual(data[at + 8:at + 12], b"\x89PNG")
            kinds.add(data[at:at + 4])
            at += size
        self.assertTrue({b"ic07", b"ic08", b"ic09", b"ic14"} <= kinds)

    def test_build_recipe_for_both_systems(self):
        """Runs the PyInstaller recipe with stand-ins: it must hold together also for the system that is not here."""
        class Thing(mock.MagicMock):
            def __iter__(self):
                return iter(())
        for system in ("win32", "darwin"):
            made = {n: Thing() for n in ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE")}
            made["Analysis"].return_value.binaries = made["Analysis"].return_value.datas = []
            modules = {n: mock.MagicMock() for n in ("PyInstaller", "PyInstaller.utils", "PyInstaller.utils.hooks", "PyInstaller.utils.win32", "PyInstaller.utils.win32.versioninfo")}
            modules["PyInstaller.utils.hooks"].collect_submodules.return_value = []
            with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, "platform", system), mock.patch.object(sys, "path", list(sys.path)):
                exec(compile(self.read("build/TUFU-DB-Tools.spec"), "spec", "exec"), {**made, "SPECPATH": str(ROOT / "build")})
            for source, _ in made["Analysis"].call_args.kwargs["datas"]:
                self.assertTrue(Path(source).exists(), source)
            icon = Path(made["EXE"].call_args.kwargs["icon"])
            self.assertTrue(icon.is_file())
            self.assertEqual((made["EXE"].call_count, made["BUNDLE"].call_count, icon.suffix), (2, 0, ".ico") if system == "win32" else (1, 1, ".icns"))
        self.assertEqual(made["BUNDLE"].call_args.kwargs["info_plist"]["TUFUVersion"], __version__)

    def test_guide_never_asks_to_weaken_the_system(self):
        for f in (ROOT / "guide").rglob("*.md"):
            text = "\n".join(x for x in f.read_text(encoding="utf-8").splitlines() if "[!WARNING] Do not" not in x)     # a warning may name them
            self.assertIsNone(re.search(r"(?i)spctl|master-disable|Set-MpPreference|ExecutionPolicy Unrestricted|docker (volume|system) prune", text), f.name)

    def test_no_secrets_in_the_repository(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_secrets.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_uninstall_removes_only_its_own_tasks(self):
        tasks = {"mine": {"program": f'"{sys.executable}"'}, "other": {"program": "C:\\elsewhere\\TUFU-DB-Tools.exe"}}
        with mock.patch.object(scheduler, "os_tasks", return_value=tasks), mock.patch.object(scheduler, "unregister") as u:
            self.assertEqual(main.release_schedules(), 0)
        u.assert_called_once_with("mine")


class TestCollect(unittest.TestCase):
    """scripts/collect-release.py puts the files of several computers together."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("collect_release", ROOT / "scripts" / "collect-release.py")
        cls.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.tool)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder, self.mac = Path(tmp.name, "release"), Path(tmp.name, "mac")
        self.folder.mkdir(), self.mac.mkdir()
        self.name = f"TUFU-DB-Tools-{__version__}-"
        (self.folder / f"{self.name}Windows-x64-Setup.exe").write_bytes(b"setup")
        (self.mac / f"{self.name}macOS-ARM64.dmg").write_bytes(b"arm")
        self.tool.write_sums(self.mac)

    def run_tool(self, signing="Development", *more):
        with mock.patch("sys.argv", ["x", __version__, str(self.folder), "--signing", signing, *more]), mock.patch("builtins.print"):
            self.tool.main()
        return (self.folder / "RELEASE_NOTES.md").read_text(encoding="utf-8")

    def test_files_of_two_computers(self):
        text = self.run_tool("Development", "--add", str(self.mac))
        self.tool.check(self.folder, __version__)
        for part in ("macOS-ARM64.dmg", "not publicly trusted", "not notarized", "Not in this release: Mac with an Intel processor."):
            self.assertIn(part, text)
        self.assertNotIn("macOS-Intel.dmg", text)
        self.assertEqual(len(self.tool.sums(self.folder)), 3)

    def test_unsigned_is_said(self):
        text = self.run_tool("None")
        self.assertIn("**The Windows files are not signed.**", text)
        self.assertNotIn("CN=TUFU-DEV", text)

    def test_changed_foreign_and_double_files_are_refused(self):
        dmg = self.mac / f"{self.name}macOS-ARM64.dmg"
        dmg.write_bytes(b"changed")
        with self.assertRaisesRegex(SystemExit, "wrong checksum"):
            self.run_tool("Development", "--add", str(self.mac))
        (self.mac / "settings.json").write_text("{}")
        self.tool.write_sums(self.mac)
        with self.assertRaisesRegex(SystemExit, "do not belong"):
            self.run_tool("Development", "--add", str(self.mac))
        (self.mac / "settings.json").unlink()
        self.tool.write_sums(self.mac)
        (self.folder / dmg.name).write_bytes(b"mine")
        with self.assertRaisesRegex(SystemExit, "already"):
            self.run_tool("Development", "--add", str(self.mac))
        self.assertEqual((self.folder / dmg.name).read_bytes(), b"mine")


if __name__ == "__main__":
    unittest.main()
