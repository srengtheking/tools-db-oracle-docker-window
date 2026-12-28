"""The rules of Windows and macOS, both checked on every system. Nothing here needs a Mac except the class at the end."""

import helpers  # first: isolates settings and credentials
import datetime
import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import system
from app.docker_manager import DockerManager
from app.security import credentials
from app.services import container_spec as cs
from app.services import host, scheduler
from app.services.docker_service import architecture
from app.system.base import System
from app.system.macos import LABEL, Launchd, MacApi, MacOS
from app.system.windows import Windows

MAC, WIN = MacOS(), Windows()


def on(which):
    return mock.patch.object(system, "current", which)


def spec(**kw):
    base = dict(image="hunsreng/oracle12c:tufu", name="ora", storage="volume", volume="ora-data", password="Abcdef12")
    return cs.ContainerSpec(**{**base, **kw})


class TestPaths(unittest.TestCase):
    def test_folder_or_volume(self):
        for s, yes, no in ((WIN, ["C:\\x", "d:/x"], ["/Users/a", "oracle-data", ""]), (MAC, ["/Users/a", "/Volumes/Disk/x"], ["oracle-data", "C:\\x", ""])):
            self.assertTrue(all(s.is_folder(p) for p in yes), s.name)
            self.assertFalse(any(s.is_folder(p) for p in no), s.name)

    def test_sources_as_docker_reports_them(self):
        for src in ("C:\\data\\x", "C:/data/x", "/run/desktop/mnt/host/c/data/x", "/host_mnt/c/data/x", "/mnt/c/data/x"):
            self.assertEqual(WIN.local_folder(src), "C:\\data\\x")
        self.assertEqual(MAC.local_folder("/host_mnt/Users/me/dump"), "/Users/me/dump")
        self.assertEqual(MAC.local_folder("/Users/me/dump/"), "/Users/me/dump")
        self.assertEqual((MAC.local_folder("volume"), MAC.local_folder("")), ("", ""))

    def test_roots_are_refused(self):
        for p in ("/", "/Users", "/Users/me", "/Volumes/Disk", "/System/Library", "/Library/x", "/private/etc", "/Applications/Docker.app", "/usr/bin"):
            self.assertTrue(MAC.is_root(p), p)
        for p in ("/Users/me/OracleData", "/Volumes/Disk/oracle", "/usr/local/oracle"):
            self.assertFalse(MAC.is_root(p), p)
        self.assertTrue(WIN.is_root("C:\\") and WIN.is_root("d:"))
        self.assertFalse(WIN.is_root("C:\\Data"))

    def test_same_folder_in_another_spelling(self):
        self.assertEqual(MAC.key("/Users/Me/Dump/"), MAC.key("/users/me//dump"))
        self.assertEqual(MAC.key("/tmp/x"), MAC.key("/private/tmp/x"))
        self.assertEqual(WIN.key("C:/Data/X/"), WIN.key("c:\\data\\x"))
        self.assertTrue(MAC.inside(MAC.key("/Users/me/a/b"), MAC.key("/Users/me/a")))
        self.assertFalse(MAC.inside(MAC.key("/Users/me/ab"), MAC.key("/Users/me/a")))

    def test_links_do_not_hide_an_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            real, link = Path(d) / "real", Path(d) / "link"
            real.mkdir()
            helpers.make_link(real, link)
            self.assertTrue(cs.overlap(str(link / "sub"), str(real)))
            self.assertFalse(cs.overlap(str(link), str(Path(d) / "realx")))

    def test_mac_folders_in_the_checks(self):
        # Links of a Mac cannot be followed on Windows, so only the spelling is compared here
        with on(MAC), mock.patch.object(MAC, "canonical", MAC.key):
            r = cs.check_mapped_folders(spec(storage="folder", data_folder="/Users/me", dump_folder="/Users/me/dump"), [])
            self.assertTrue(any("whole drive or a folder of the system" in c.detail for c in r))
            self.assertTrue(any("overlap" in c.detail for c in r))
            self.assertEqual(r[0].title, "Mac folders")
            other = {"name": "old", "mounts": [{"type": "bind", "source": "/Users/me/ora/data", "target": "/opt/oracle/oradata"}]}
            r = cs.check_mapped_folders(spec(storage="folder", data_folder="/Users/me/ORA/data"), [other])
            self.assertEqual(r[0].status, cs.FAIL)
            kinds = [m[0] for m in spec(dump_folder="/Users/me/dump", extra_mounts=[("/Users/me/s", "/s", True), ("vol", "/v", False)]).mounts()]
            self.assertEqual(kinds, ["volume", "bind", "bind", "volume"])

    def test_dump_folder_of_a_mac_container(self):
        d = DockerManager()
        mounts = [{"Type": "bind", "Source": "/host_mnt/Users/me/ora", "Destination": "/opt/oracle/dpdump"}, {"Type": "volume", "Source": "/var/lib/docker/x", "Destination": "/opt/oracle/oradata"}]
        with on(MAC), mock.patch.object(d, "inspect_container_mounts", return_value=(True, mounts, "")):
            ok, info, _ = d.resolve_dump_mount("ora")
            self.assertEqual((ok, info["windows_path"], info["container_path"]), (True, "/Users/me/ora", "/opt/oracle/dpdump"))
            if os.name != "nt":
                ok, info, _ = d.resolve_dump_mount("ora", "/Users/me/ora/Sub")
                self.assertEqual((ok, info["container_path"]), (True, "/opt/oracle/dpdump/Sub"))
                self.assertFalse(d.resolve_dump_mount("ora", "/Users/me/other")[0])


class TestWords(unittest.TestCase):
    def test_mac_names(self):
        for text, want in {"Passwords are kept in Windows Credential Manager": "Passwords are kept in the macOS Keychain", "Windows folder": "Mac folder", "Repair Windows task": "Repair macOS task",
                           "Oracle images do not run as Windows containers.": "Oracle images do not run as Windows containers.", "read as Windows-1252": "read as Windows-1252",
                           "Login from Windows tested": "Login from macOS tested", "Nothing to do": "Nothing to do"}.items():
            self.assertEqual(MAC.words(text), want)
            self.assertEqual(WIN.words(text), text)

    def test_language_switch_with_mac_names(self):
        from app.ui import i18n
        with mock.patch.object(i18n, "words", MAC.words), mock.patch.object(i18n, "LANG", "en"):
            self.assertEqual(i18n.t("Windows folder"), "Mac folder")

    def test_no_text_with_a_wrong_article(self):
        """'in the the macOS Keychain' and the like."""
        import re
        for f in Path(__file__).resolve().parents[1].glob("app/**/*.py"):
            for text in re.findall(r'"([^"\n]*Windows[^"\n]*)"', f.read_text(encoding="utf-8")):
                self.assertNotRegex(MAC.words(text), r"(?i)\b(the|a) the\b|\ba mac folder of mac", f.name)


class TestSecrets(unittest.TestCase):
    def test_never_a_file(self):
        """Without a protected store the password stays in memory. The Keychain is chosen on a Mac."""
        with on(System()), mock.patch.dict(os.environ):
            os.environ.pop("TUFU_MEMORY_CREDENTIALS")
            self.assertFalse(credentials.default_store().persistent)
        from app.security.keychain import KeychainStore
        self.assertIs(MAC.credential_store(), KeychainStore)
        self.assertIs(WIN.credential_store(), credentials.WindowsStore)
        self.assertNotIn("subprocess", (Path(credentials.__file__).with_name("keychain.py")).read_text(encoding="utf-8"))


class TestLaunchd(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.agent, self.calls = Launchd(Path(d.name) / "LaunchAgents"), []
        self.agent._ctl = lambda *a: (self.calls.append(a), (0, "last exit code = 0"))[1]
        p = mock.patch.object(os, "getuid", lambda: 501, create=True)
        p.start()
        self.addCleanup(p.stop)

    def schedule(self, **kw):
        return scheduler.new_schedule(**{"id": "0000beef", "profile": "x", **kw})

    def test_file_and_commands(self):
        s = self.schedule(frequency="WEEKLY", days=["SUN", "WED"], time="06:05")
        self.agent.register(s, ["/Applications/TUFU DB Tools.app/Contents/MacOS/TUFU DB Tools", "--run-schedule", s["id"]])
        d = plistlib.loads(self.agent.file(s["id"]).read_bytes())
        self.assertEqual(d["StartCalendarInterval"], [{"Hour": 6, "Minute": 5, "Weekday": 0}, {"Hour": 6, "Minute": 5, "Weekday": 3}])
        self.assertEqual((d["Label"], d["RunAtLoad"], d["ProgramArguments"][1:]), (LABEL + "0000beef", False, ["--run-schedule", "0000beef"]))
        self.assertEqual([c[0] for c in self.calls], ["bootout", "enable", "bootstrap"])
        t = self.agent.tasks()["0000beef"]
        self.assertEqual((t["state"], t["result"]), ("Ready", "0"))
        self.agent.unregister("0000beef")
        self.assertEqual(self.agent.tasks(), {})

    def test_off_and_other_programs(self):
        s = self.schedule(enabled=False)
        self.agent.register(s, ["/Applications/x", "--run-schedule", s["id"]])
        self.assertNotIn("bootstrap", [c[0] for c in self.calls])
        self.assertEqual(self.agent.tasks()["0000beef"]["state"], "Disabled")
        (self.agent.folder / "com.example.other.plist").write_bytes(b"broken")
        self.assertEqual(list(self.agent.tasks()), ["0000beef"])

    def test_refuses_a_place_that_will_vanish(self):
        for p in ("/private/var/folders/x/AppTranslocation/1/d/TUFU.app/x", "/Volumes/TUFU DB Tools/TUFU.app/x"):
            with self.assertRaises(OSError):
                self.agent.register(self.schedule(), [p])

    def test_monthly_and_daily(self):
        self.assertEqual(Launchd.when(self.schedule(frequency="MONTHLY", day_of_month=5)), [{"Hour": 22, "Minute": 0, "Day": 5}])
        self.assertEqual(Launchd.when(self.schedule()), [{"Hour": 22, "Minute": 0}])

    def test_due(self):
        at = lambda text: datetime.datetime.fromisoformat(text)
        s = self.schedule(every=3, start="2026-12-01")
        self.assertTrue(scheduler.due(s, at("2026-12-01 22:00:05")))
        self.assertFalse(scheduler.due({**s, "last_run": at("2026-12-01 22:04").timestamp()}, at("2026-12-02 22:00:05")))
        self.assertFalse(scheduler.due({**s, "last_run": at("2026-12-01 22:04").timestamp()}, at("2026-12-03 22:00:05")))
        self.assertTrue(scheduler.due({**s, "last_run": at("2026-12-01 22:04").timestamp()}, at("2026-12-04 22:00:05")))
        self.assertTrue(scheduler.due({**s, "last_run": at("2026-12-01 22:04").timestamp()}, at("2026-12-05 08:10")))      # slept on the 4th, woke up on the 5th
        self.assertFalse(scheduler.due({**s, "last_run": at("2026-12-05 08:20").timestamp()}, at("2026-12-05 22:00:05")))
        self.assertFalse(scheduler.due(self.schedule(start="2026-12-10"), at("2026-12-09 22:00:05")))
        self.assertTrue(scheduler.due(self.schedule(start="2026-12-01"), at("2026-12-09 21:59:40")))       # launchd was a little early

    def test_scheduler_uses_it(self):
        with on(MAC), mock.patch.object(MAC, "tasks", self.agent):
            s = self.schedule()
            scheduler.register(s)
            self.assertTrue(scheduler.registered(s["id"]))
            with mock.patch.object(scheduler, "launch_command", return_value=(self.agent.tasks()[s["id"]]["program"], "")):
                self.assertEqual(scheduler.task_state(s, scheduler.os_tasks()[s["id"]]), "ok")
            scheduler.unregister(s["id"])
            self.assertEqual(scheduler.os_tasks(), {})


class TestProcessor(unittest.TestCase):
    def check(self, image, engine, emulate=""):
        out = []
        cs.check_architecture(lambda *a: out.append(a), image, engine, emulate)
        return out[0][1] if out else None

    def test_emulation_is_never_automatic(self):
        self.assertEqual(self.check("amd64", "amd64"), cs.OK)
        self.assertEqual(self.check("amd64", "arm64"), cs.FAIL)
        self.assertEqual(self.check("amd64", "arm64", "amd64"), cs.WARN)
        self.assertIsNone(self.check("", "arm64"))
        self.assertNotIn("--platform", spec().create_args())
        self.assertIn("linux/amd64", spec(emulate="amd64").create_args())
        self.assertIn('platform: "linux/amd64"', cs.compose_yaml(spec(emulate="amd64")))
        self.assertNotIn("platform", cs.compose_yaml(spec()))

    def test_names(self):
        self.assertEqual([architecture(x) for x in ("x86_64", "aarch64", "arm64/v8", "AMD64", "")], ["amd64", "arm64", "arm64", "amd64", ""])

    def test_rosetta_does_not_hide_the_real_processor(self):
        with mock.patch("app.system.base.platform.machine", return_value="x86_64"), mock.patch("app.system.macos.run", return_value="1\n"):
            self.assertEqual(MAC.machine(), "arm64")
        with mock.patch("app.system.base.platform.machine", return_value="x86_64"), mock.patch("app.system.macos.run", return_value=""):
            self.assertEqual(MAC.machine(), "amd64")


class TestCommands(unittest.TestCase):
    def test_bash_preview_and_script(self):
        with on(MAC):
            s = spec(dump_folder="/Users/me/O'Brien $(x)", password_in_env=True)
            text = cs.shell_script(s)
        self.assertTrue(text.startswith("#!/bin/bash"))
        self.assertIn("read -rsp", text)
        self.assertNotIn("Abcdef12", text)
        self.assertIn("'type=bind,source=/Users/me/O'\"'\"'Brien $(x)", text)
        with on(WIN):
            self.assertIn("SecureString", cs.shell_script(spec(password_in_env=True)))

    def test_ports_from_netstat(self):
        text = "tcp4       0      0  127.0.0.1.1521         *.*                    LISTEN\ntcp6       0      0  *.8080                 *.*                    LISTEN\ntcp4  0  0  10.0.0.2.50111  1.2.3.4.443  ESTABLISHED\n"
        self.assertEqual(MacApi.ports(text), {1521, 8080})
        self.assertIsNone(MacApi.ports(""))

    def test_docker_is_found_from_the_finder(self):
        """A program started by a double click has a short PATH on a Mac."""
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin"}), mock.patch("app.system.base.os.path.isdir", return_value=True):
            MAC.prepare()
            self.assertIn("/usr/local/bin", os.environ["PATH"].split(os.pathsep))
            before = os.environ["PATH"]
            MAC.prepare()
            self.assertEqual(os.environ["PATH"], before)

    def test_data_folder(self):
        self.assertEqual(MAC.data_root().parts[-4:], ("Library", "Application Support", "TUFU-DEV", "TUFU DB Tools"))


class TestThisSystem(unittest.TestCase):
    """The real calls of the system that runs the tests."""

    def test_lock(self):
        with tempfile.TemporaryDirectory() as d:
            with open(Path(d) / "a", "a+b") as one, open(Path(d) / "a", "a+b") as two:
                system.current.lock(one)
                with self.assertRaises(OSError):
                    system.current.lock(two)
                system.current.unlock(one)
                system.current.lock(two)
                system.current.unlock(two)

    def test_process(self):
        self.assertIn("python", system.current.process_name(os.getpid()))
        self.assertEqual(system.current.process_name(2 ** 22 + 12345), "")

    @unittest.skipUnless(os.name == "nt" or sys.platform == "darwin", "measured on Windows and macOS")
    def test_measurements(self):
        total, free, percent = host.api.memory()
        self.assertTrue(1 << 30 < total and 0 < free <= total and 0 <= percent <= 100)
        idle, all_ = host.api.cpu_times()
        self.assertTrue(0 < idle <= all_)
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            self.assertIn(s.getsockname()[1], host.api.listening_ports())
        self.assertIn(host.api.dark(), (True, False))


@unittest.skipUnless(sys.platform == "darwin", "needs macOS")
class TestRealMac(unittest.TestCase):
    def test_keychain(self):
        """In a keychain entry of its own, which is deleted again."""
        from app.security.keychain import KeychainStore
        store = KeychainStore("TUFU-DB-Tools-Test/")
        name, secret = f"test-{os.getpid()}", "Not-a-real-secret-ខ្មែរ"
        self.addCleanup(store.delete, name)
        self.assertIsNone(store.get(name))
        store.set(name, secret)
        self.assertEqual(store.get(name), secret)
        store.set(name, "changed")
        self.assertEqual(store.get(name), "changed")
        store.delete(name)
        self.assertIsNone(store.get(name))

    def test_launchd(self):
        """A schedule that is years away is registered, listed and removed."""
        s = scheduler.new_schedule(id=f"{os.getpid():08x}"[-8:], profile="x", frequency="MONTHLY", day_of_month=1)
        self.addCleanup(scheduler.unregister, s["id"])
        scheduler.register(s)
        self.assertEqual(scheduler.os_tasks()[s["id"]]["state"], "Ready")
        scheduler.unregister(s["id"])
        self.assertNotIn(s["id"], scheduler.os_tasks())


if __name__ == "__main__":
    unittest.main()
