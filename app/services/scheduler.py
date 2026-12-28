"""Scheduled backups through Windows Task Scheduler or launchd on macOS, so they run while the application is closed."""

import datetime
import gzip
import json
import os
import re
import subprocess
import sys
import time
import uuid
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Tuple
from xml.sax.saxutils import escape

from app import system
from app.core.jobs import Job, JobFailed
from app.core.paths import data_dir
from app.security.validate import file_name

FOLDER = "TUFU-DEV"
DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
EXPLANATION = system.words("Scheduled backups run while this application is closed, but the computer must be on, you must be signed in to "
               "Windows, and Docker Desktop and the Oracle container must be running at that time.")


def new_schedule(**kw) -> Dict[str, Any]:
    s = {"id": uuid.uuid4().hex[:8], "name": "Daily backup", "profile": "", "frequency": "DAILY", "every": 1, "days": ["MON"],
         "day_of_month": 1, "time": "22:00", "start": datetime.date.today().isoformat(), "backup_type": "FULL", "target": "", "compress": "GZIP", "keep": 0,
         "retries": 1, "enabled": True, "last_run": 0, "last_result": ""}
    s.update(kw)
    return s


def prefix(s: Dict[str, Any]) -> str:
    """Files of one schedule always start with this, so retention can never match other backups."""
    return f"SCHED_{s['id'].upper()}"


def validate(s: Dict[str, Any]):
    if not re.fullmatch(r"[0-9a-f]{8}", s["id"]):
        raise ValueError("Invalid schedule id.")
    if not s["name"].strip() or not s["profile"]:
        raise ValueError("Enter a name and choose a connection profile.")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", s["time"]):
        raise ValueError("The time must look like 22:30.")
    if s["frequency"] not in ("DAILY", "WEEKLY", "MONTHLY"):
        raise ValueError("Unknown frequency.")
    if s["frequency"] == "WEEKLY" and (not s["days"] or any(d not in DAYS for d in s["days"])):
        raise ValueError("Choose at least one day of the week.")
    if s["frequency"] == "MONTHLY" and not 1 <= int(s["day_of_month"]) <= 28:
        raise ValueError("The day of the month must be 1 to 28, so that it exists in every month.")
    if not 1 <= int(s["every"]) <= 365 or int(s["keep"]) < 0 or not 0 <= int(s["retries"]) <= 5:
        raise ValueError("Check the interval, retention and retry values.")
    start_date(s)
    if s["backup_type"] != "FULL" and not s["target"].strip():
        raise ValueError("Enter the schemas or tables to back up.")


def start_date(s: Dict[str, Any]) -> datetime.date:
    """First day of the schedule. Intervals of several days or weeks are counted from it."""
    try:
        return datetime.date.fromisoformat(s.get("start") or datetime.date.today().isoformat())
    except ValueError:
        raise ValueError("The start date must look like 2027-01-31.")


def launch_parts(sid: str) -> List[str]:
    """The command for launchd, which takes a list."""
    main = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve().parents[2] / "main.py")]
    return [sys.executable, *main, "--run-schedule", sid]


def launch_command(sid: str) -> Tuple[str, str]:
    """(program, arguments) for Windows"""
    if getattr(sys, "frozen", False):
        return sys.executable, f"--run-schedule {sid}"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    main = Path(__file__).resolve().parents[2] / "main.py"
    return str(pythonw if pythonw.exists() else sys.executable), f'"{main}" --run-schedule {sid}'


def task_name(sid: str) -> str:
    return f"\\{FOLDER}\\TUFU DB Backup {sid}"


_XML_DAYS = dict(zip(DAYS, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")))
_XML_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def task_xml(s: Dict[str, Any]) -> str:
    """The task definition. XML has fixed date formats, unlike the schtasks options, which depend on the Windows region."""
    validate(s)
    every = int(s["every"])
    if s["frequency"] == "DAILY":
        when = f"<ScheduleByDay><DaysInterval>{every}</DaysInterval></ScheduleByDay>"
    elif s["frequency"] == "WEEKLY":
        when = (f"<ScheduleByWeek><DaysOfWeek>{''.join(f'<{_XML_DAYS[d]} />' for d in DAYS if d in s['days'])}</DaysOfWeek>"
                f"<WeeksInterval>{every}</WeeksInterval></ScheduleByWeek>")
    else:
        when = (f"<ScheduleByMonth><DaysOfMonth><Day>{int(s['day_of_month'])}</Day></DaysOfMonth>"
                f"<Months>{''.join(f'<{m} />' for m in _XML_MONTHS)}</Months></ScheduleByMonth>")
    program, arguments = launch_command(s["id"])
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Author>TUFU-DEV</Author><Description>{escape(s['name'])} - backup by TUFU DB Tools</Description></RegistrationInfo>
  <Triggers><CalendarTrigger><StartBoundary>{start_date(s).isoformat()}T{s['time']}:00</StartBoundary><Enabled>true</Enabled>{when}</CalendarTrigger></Triggers>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>P1D</ExecutionTimeLimit><Enabled>{str(bool(s['enabled'])).lower()}</Enabled></Settings>
  <Actions><Exec><Command>{escape(program)}</Command><Arguments>{escape(arguments)}</Arguments></Exec></Actions>
</Task>
"""


def _schtasks(args: List[str]) -> Tuple[int, str]:
    p = subprocess.run(["schtasks.exe"] + args, capture_output=True, text=True, errors="replace", timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return p.returncode, (p.stdout + p.stderr).strip()


def register(s: Dict[str, Any]):
    """Create or replace the task of the system. A schedule that is off gets a disabled task."""
    if system.current.tasks:
        validate(s)
        return system.current.tasks.register(s, launch_parts(s["id"]))
    path = data_dir() / f"task-{s['id']}-{os.getpid()}.xml"
    path.write_text(task_xml(s), encoding="utf-16")
    try:
        code, out = _schtasks(["/Create", "/F", "/TN", task_name(s["id"]), "/XML", str(path)])
    finally:
        path.unlink(missing_ok=True)
    if code != 0:
        raise OSError(f"Windows Task Scheduler refused the schedule: {out}")


def unregister(sid: str):
    if system.current.tasks:
        return system.current.tasks.unregister(sid)
    if _schtasks(["/Query", "/TN", task_name(sid)])[0] == 0:
        code, out = _schtasks(["/Delete", "/F", "/TN", task_name(sid)])
        if code != 0:
            raise OSError(out)


def registered(sid: str) -> bool:
    if system.current.tasks:
        return sid in system.current.tasks.tasks()
    return _schtasks(["/Query", "/TN", task_name(sid)])[0] == 0


_TASKS_PS = f"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$iso = {{ param($d) if ($d -and $d.Year -gt 2000) {{ $d.ToString('yyyy-MM-ddTHH:mm:ss') }} else {{ '' }} }}
$r = @(Get-ScheduledTask -TaskPath '\\{FOLDER}\\' -ErrorAction SilentlyContinue | Where-Object TaskName -like 'TUFU DB Backup *' | ForEach-Object {{
  $i = $_ | Get-ScheduledTaskInfo
  @{{ id = $_.TaskName.Substring(15); state = [string]$_.State; program = $_.Actions[0].Execute
     next = (& $iso $i.NextRunTime); last = (& $iso $i.LastRunTime); result = [string]$i.LastTaskResult }} }})
ConvertTo-Json -Compress -InputObject $r
"""


def os_tasks() -> Dict[str, Dict[str, Any]]:
    """What the system itself knows about our tasks, by schedule id. Raises OSError when that cannot be read."""
    if system.current.tasks:
        return system.current.tasks.tasks()
    try:
        # Without the module path of PowerShell 7, when the program was started from there: Windows PowerShell cannot load those modules
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _TASKS_PS], capture_output=True, text=True, env=env,
                           encoding="utf-8", errors="replace", timeout=40, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rows = json.loads(p.stdout.strip().lstrip("\ufeff"))       # no tasks is "[]". Nothing at all is an error
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise OSError(f"Windows Task Scheduler could not be read: {e}")
    return {r["id"]: r for r in rows}


def task_state(s: Dict[str, Any], task: Dict[str, Any]) -> str:
    """ok | off | Missing | Program moved | Differs. Anything but ok and off is solved by Repair."""
    if not task:
        return "Missing"
    program = os.path.expandvars((task.get("program") or "").strip('"'))
    if os.path.normcase(program) != os.path.normcase(launch_command(s["id"])[0]) and not os.path.exists(program):
        return "Program moved"
    if (task.get("state") == "Disabled") == bool(s["enabled"]):
        return "Differs"
    return "ok" if s["enabled"] else "off"


def next_run(s: Dict[str, Any], now: datetime.datetime = None):
    """
    Calculated next time, or None when the schedule is off. This is an estimate: Windows starts the task,
    so os_tasks() has the real time.
    """
    if not s["enabled"]:
        return None
    now = now or datetime.datetime.now()
    h, m = map(int, s["time"].split(":"))
    start, every = start_date({"start": s.get("start") or now.date().isoformat()}), int(s["every"])
    day = max(now.date(), start)
    for _ in range(366 * 8):
        at = datetime.datetime.combine(day, datetime.time(h, m))
        if at > now and _hit(s, day, start, every):
            return at
        day += datetime.timedelta(days=1)
    return None


def _hit(s: Dict[str, Any], day: datetime.date, start: datetime.date, every: int) -> bool:
    """Is this a day of the schedule?"""
    sunday = lambda d: d - datetime.timedelta(days=(d.weekday() + 1) % 7)   # Task Scheduler weeks start on Sunday
    if day < start:
        return False
    if s["frequency"] == "DAILY":
        return (day - start).days % every == 0
    if s["frequency"] == "WEEKLY":
        return DAYS[day.weekday()] in s["days"] and (sunday(day) - sunday(start)).days // 7 % every == 0
    return day.day == int(s["day_of_month"])


def due(s: Dict[str, Any], now: datetime.datetime = None) -> bool:
    """
    launchd knows no 'every 3 days' and no first day, so it starts the program on every day that is possible, and this
    decides. A Mac that slept starts it after waking up, maybe on the next day: the planned time since the last run counts.
    """
    now = now or datetime.datetime.now()
    h, m = map(int, s["time"].split(":"))
    start, every = start_date(s), int(s["every"])
    last = datetime.datetime.fromtimestamp(s.get("last_run") or 0) if s.get("last_run") else None
    for back in range(0, 8):
        day = now.date() - datetime.timedelta(days=back)
        at = datetime.datetime.combine(day, datetime.time(h, m))
        if at <= now + datetime.timedelta(minutes=1) and _hit(s, day, start, every):
            return last is None or last < at
    return False


@contextmanager
def only_one(sid: str):
    """Held while a schedule runs, by any process. The system releases it even when the process is killed."""
    folder = data_dir() / "locks"
    folder.mkdir(exist_ok=True)
    with open(folder / f"schedule-{sid}.lock", "a+b") as f:
        try:
            system.current.lock(f)
        except OSError:
            raise JobFailed("This schedule is already running, so it was not started a second time.")
        try:
            yield
        finally:
            system.current.unlock(f)


def verified(s: Dict[str, Any], path) -> bool:
    """The new backup is really there: right name, not empty, and a compressed file can be read to its end."""
    path = Path(path) if path else None
    if not path or not path.name.startswith(prefix(s) + "_") or not path.is_file() or not path.stat().st_size:
        return False
    try:
        if path.suffix.lower() == ".gz":
            with gzip.open(path) as f:
                while f.read(4 << 20):
                    pass
        elif path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as z:
                return z.testzip() is None
    except (OSError, EOFError, zlib.error, zipfile.BadZipFile):
        return False
    return True


def retention_candidates(s: Dict[str, Any], folder: str) -> List[Path]:
    """Backups of this schedule beyond the newest 'keep'. Nothing else can ever be returned."""
    keep = int(s["keep"])
    if keep <= 0 or not folder:
        return []
    pattern = re.compile(rf"^{prefix(s)}_(\d{{8}}_\d{{6}})\.(DMP|DMP\.gz|zip|LOG)$", re.I)
    sets: Dict[str, List[Path]] = {}
    for f in Path(folder).iterdir():
        m = pattern.match(f.name)
        if m and f.is_file():
            sets.setdefault(m.group(1), []).append(f)
    # Only sets with a dump count as backups; a log alone means a failed run
    good = sorted((k for k, fs in sets.items() if any(not f.name.upper().endswith(".LOG") for f in fs)), reverse=True)
    if len(good) <= keep:
        return []
    return sorted(f for k, fs in sets.items() if k < good[keep - 1] for f in fs)


def run(job: Job, ctx, sid: str, manual: bool = False):
    """One scheduled backup. manual = the user pressed Run now, which also works while the schedule is off."""
    s = ctx.store.schedule(sid)
    if not s:
        raise JobFailed(f"Schedule {sid} does not exist any more.")
    if not s["enabled"] and not manual:
        raise JobFailed(f"The schedule '{s['name']}' is turned off, so nothing was backed up.")
    with only_one(sid):
        return _run(job, ctx, s)


def _run(job: Job, ctx, s: Dict[str, Any]):
    """The backup with its retries, then retention if (and only if) the backup worked and could be verified."""
    sid = s["id"]
    prof = ctx.profile(s["profile"])
    ok, msg = False, ""
    try:
        for attempt in range(int(s["retries"]) + 1):
            if attempt:
                job.status(f"Waiting before retry {attempt}", state="Waiting")
                job.stop_event.wait(60)
                job.check_cancel()
            ok, msg, path = ctx.backup(prof).execute_backup(
                prof, job.log, lambda t, p: job.status(t), job.stop_event, s["backup_type"], s["target"], prefix(s),
                compress=bool(s["compress"]), compress_format=s["compress"] or "GZIP", profile_name=s["profile"])
            job.check_cancel()
            if ok:
                break
            job.log(msg)
        if not ok:
            raise JobFailed(msg)
        if int(s["keep"]):
            job.status("Verifying the new backup")
            if not verified(s, path):
                job.warn("The new backup file could not be verified, so no older backup was deleted.")
                return msg
        for f in retention_candidates(s, str(Path(path).parent)):
            file_name(f.name)
            job.log(f"Retention (keep {s['keep']}): deleting {f.name}")
            os.remove(f)
    finally:
        fresh = ctx.store.schedule(sid) or s
        fresh.update(last_run=time.time(), last_result="Completed" if ok else f"Failed: {msg[:200]}")
        ctx.store.save_schedule(fresh)
    return msg
