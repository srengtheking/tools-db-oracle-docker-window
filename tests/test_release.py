"""The version has one source, and the release files agree with it."""

import helpers  # first: isolates settings and credentials
import hashlib
import importlib.util
import json
import os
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
            text = "\n".join(x for x in f.read_text(encoding="utf-8").splitlines() if not re.search(r"\[!WARNING\] (Do not|\u1780\u17bb\u17c6\u1794\u17d2\u179a\u17be)", x))     # a warning may name them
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

    def run_tool(self, signing="Development", *more, really=None):
        """really: how the files are signed in truth; by default as expected."""
        def look(path):
            mode = really or ("Ad-hoc" if path.suffix == ".dmg" else signing)
            return {"mode": mode, "signer": "CN=TUFU-DEV" if mode == "Development" else "", "thumbprint": "", "timestamp": False}
        with mock.patch("sys.argv", ["x", __version__, str(self.folder), "--signing", signing, *more]), mock.patch("builtins.print"), mock.patch.object(self.tool, "inspect", side_effect=look) as self.looked:
            self.tool.main()
        return (self.folder / "RELEASE_NOTES.md").read_text(encoding="utf-8")

    def entries(self):
        return {e["filename"].removeprefix(self.name): e for e in json.loads((self.folder / "release-metadata.json").read_text(encoding="utf-8"))["artifacts"]}

    def test_files_of_two_computers(self):
        text = self.run_tool("Development", "--add", str(self.mac))
        self.tool.check(self.folder, __version__)
        for part in ("macOS-ARM64.dmg", "not publicly trusted", "not notarized", "Not in this release: Mac with an Intel processor."):
            self.assertIn(part, text)
        self.assertNotIn("macOS-Intel.dmg", text)
        self.assertLessEqual({f"{self.name}Windows-x64-Setup.exe", f"{self.name}macOS-ARM64.dmg", "release-metadata.json"}, set(self.tool.sums(self.folder)))

    def test_metadata_of_each_file(self):
        self.run_tool("Development", "--add", str(self.mac))
        e = self.entries()
        self.assertEqual(set(e), {"Windows-x64-Setup.exe", "macOS-ARM64.dmg"})
        self.assertEqual({k: (x["platform"], x["architecture"], x["signing"]["mode"], x["size"], x["version"]) for k, x in e.items()},
                         {"Windows-x64-Setup.exe": ("Windows", "x64", "Development", 5, __version__), "macOS-ARM64.dmg": ("macOS", "arm64", "Ad-hoc", 3, __version__)})
        for name, x in e.items():
            self.assertEqual(x["sha256"], hashlib.sha256((self.folder / f"{self.name}{name}").read_bytes()).hexdigest())
            self.assertTrue(x["tested"])

    def test_metadata_from_the_computer_that_could_read_the_signature(self):
        """The Mac file is not looked at again on Windows: its own entry travels with it, tied to the checksum."""
        with mock.patch("sys.argv", ["x", __version__, str(self.mac), "--signing", "None"]), mock.patch("builtins.print"), \
                mock.patch.object(self.tool, "inspect", return_value={"mode": "Ad-hoc", "signer": "", "thumbprint": "", "timestamp": False}):
            self.tool.main()
        self.run_tool("Development", "--add", str(self.mac))
        self.assertEqual([c.args[0].suffix for c in self.looked.call_args_list], [".exe"])
        self.assertEqual(self.entries()["macOS-ARM64.dmg"]["signing"]["mode"], "Ad-hoc")
        f = self.mac / "release-metadata.json"
        for old, new in (('"Ad-hoc"', '"Signed by Apple"'), (f'"version": "{__version__}"', '"version": "9.9.9"'), ('"size": 3', '"size": 4')):
            good = f.read_text(encoding="utf-8")
            f.write_text(good.replace(old, new), encoding="utf-8")
            self.tool.write_sums(self.mac)
            with self.assertRaisesRegex(SystemExit, "is wrong"):
                self.tool.check(self.mac, __version__)
            f.write_text(good, encoding="utf-8")

    def test_unsigned_is_said(self):
        text = self.run_tool("None")
        self.assertIn("**The Windows files are not signed.**", text)
        self.assertNotIn("CN=TUFU-DEV", text)
        self.assertEqual(self.entries()["Windows-x64-Setup.exe"]["signing"]["mode"], "None")

    def test_a_file_that_is_not_signed_as_said_stops_the_release(self):
        for said, really in (("Development", "None"), ("Production", "Development"), ("None", "Development")):
            with self.subTest(said=said, really=really), self.assertRaisesRegex(SystemExit, f"signed as '{really}', but '{said}'"):
                self.run_tool(said, really=really)
        self.assertFalse((self.folder / "release-metadata.json").exists())

    def test_signature_is_never_guessed(self):
        own, other = self.tool.release_thumbprint(), "0" * 40
        found = lambda status, subject="", issuer="", thumb="", stamp=False: {"name": "x", "status": status, "subject": subject, "issuer": issuer, "thumbprint": thumb, "timestamp": stamp}
        dev = ("CN=TUFU-DEV", "CN=TUFU-DEV")
        good = {"None": found("NotSigned"), "Development": found("UnknownError", *dev, own), "Production": found("Valid", "CN=Company", "CN=Public CA", other, True)}
        for mode, f in good.items():
            self.assertEqual(self.tool.windows_mode(f, own), mode)
        for f in (found("HashMismatch", *dev, own), found("UnknownError", *dev, other), found("UnknownError"), found("Valid", "CN=Company", "CN=Public CA", other, False), found("NotTrusted", "CN=Company", "CN=Some CA", other, True)):
            with self.assertRaises(SystemExit):
                self.tool.windows_mode(f, own)

    @unittest.skipUnless(sys.platform == "win32", "reads a Windows signature")
    def test_real_unsigned_and_damaged_files(self):
        with self.assertRaises(SystemExit):                  # five letters are not a program
            self.tool.inspect(self.folder / f"{self.name}Windows-x64-Setup.exe")
        plain = self.folder / "plain.ps1"
        plain.write_text("'hello'", encoding="utf-8")
        self.assertEqual(self.tool.inspect(plain)["mode"], "None")

    @unittest.skipUnless(sys.platform == "win32", "uses Windows PowerShell")
    def test_started_from_powershell_7(self):
        """Its module path is inherited, and Windows PowerShell cannot load the modules it finds there."""
        from app.services import scheduler
        for name, cmdlet in (("Security", "Get-AuthenticodeSignature"), ("Utility", "ConvertTo-Json")):
            d = self.folder / "7" / f"Microsoft.PowerShell.{name}"
            d.mkdir(parents=True)
            (d / f"{d.name}.psd1").write_text(f"@{{ ModuleVersion='7.0.0.0'; PowerShellVersion='7.0'; CompatiblePSEditions=@('Core'); CmdletsToExport='{cmdlet}'; NestedModules='{d.name}.dll' }}")
        plain = self.folder / "plain.ps1"
        plain.write_text("'hello'", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PSModulePath": f"{self.folder / '7'};{os.environ.get('PSModulePath', '')}"}):
            self.assertEqual(self.tool.inspect(plain)["mode"], "None")
            self.assertIsInstance(scheduler.os_tasks(), dict)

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
