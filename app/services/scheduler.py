"""Scheduled backups through Windows Task Scheduler, so they run while the application is closed."""

import datetime
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple

from app.core.jobs import Job, JobFailed
from app.security.validate import file_name

FOLDER = "TUFU-DEV"
DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
EXPLANATION = ("Scheduled backups run while this application is closed, but the computer must be on, you must be signed in to "
               "Windows, and Docker Desktop and the Oracle container must be running at that time.")


def new_schedule(**kw) -> Dict[str, Any]:
    s = {"id": uuid.uuid4().hex[:8], "name": "Daily backup", "profile": "", "frequency": "DAILY", "every": 1, "days": ["MON"],
         "day_of_month": 1, "time": "22:00", "backup_type": "FULL", "target": "", "compress": "GZIP", "keep": 0,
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
    if s["backup_type"] != "FULL" and not s["target"].strip():
        raise ValueError("Enter the schemas or tables to back up.")


def launch_command(sid: str) -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --run-schedule {sid}'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    main = Path(__file__).resolve().parents[2] / "main.py"
    return f'"{pythonw if pythonw.exists() else sys.executable}" "{main}" --run-schedule {sid}'


def task_name(sid: str) -> str:
    return f"\\{FOLDER}\\TUFU DB Backup {sid}"


def create_args(s: Dict[str, Any]) -> List[str]:
    validate(s)
    a = ["/Create", "/F", "/TN", task_name(s["id"]), "/TR", launch_command(s["id"]), "/SC", s["frequency"], "/ST", s["time"]]
    if s["frequency"] == "WEEKLY":
        a += ["/D", ",".join(s["days"])]
    elif s["frequency"] == "MONTHLY":
        a += ["/D", str(int(s["day_of_month"]))]
    if s["frequency"] != "MONTHLY":
        a += ["/MO", str(int(s["every"]))]
    return a


def _schtasks(args: List[str]) -> Tuple[int, str]:
    p = subprocess.run(["schtasks.exe"] + args, capture_output=True, text=True, errors="replace", timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return p.returncode, (p.stdout + p.stderr).strip()


def register(s: Dict[str, Any]):
    code, out = _schtasks(create_args(s))
    if code != 0:
        raise OSError(f"Windows Task Scheduler refused the schedule: {out}")
    if not s["enabled"]:
        _schtasks(["/Change", "/TN", task_name(s["id"]), "/DISABLE"])


def unregister(sid: str):
    if _schtasks(["/Query", "/TN", task_name(sid)])[0] == 0:
        code, out = _schtasks(["/Delete", "/F", "/TN", task_name(sid)])
        if code != 0:
            raise OSError(out)


def registered(sid: str) -> bool:
    return _schtasks(["/Query", "/TN", task_name(sid)])[0] == 0


def next_run(s: Dict[str, Any], now: datetime.datetime = None) -> datetime.datetime:
    """Next planned time (for intervals above 1, the first possible day)."""
    now = now or datetime.datetime.now()
    h, m = map(int, s["time"].split(":"))
    for i in range(0, 400):
        d = (now + datetime.timedelta(days=i)).replace(hour=h, minute=m, second=0, microsecond=0)
        if d <= now:
            continue
        if (s["frequency"] == "DAILY" or (s["frequency"] == "WEEKLY" and DAYS[d.weekday()] in s["days"])
                or (s["frequency"] == "MONTHLY" and d.day == int(s["day_of_month"]))):
            return d
    raise ValueError("No next run.")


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


def run(job: Job, ctx, sid: str):
    """One scheduled backup, with retries, then retention if (and only if) the backup worked."""
    s = ctx.store.schedule(sid)
    if not s:
        raise JobFailed(f"Schedule {sid} does not exist any more.")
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
        for f in retention_candidates(s, str(path.parent)):
            file_name(f.name)
            job.log(f"Retention (keep {s['keep']}): deleting {f.name}")
            os.remove(f)
    finally:
        fresh = ctx.store.schedule(sid) or s
        fresh.update(last_run=time.time(), last_result="Completed" if ok else f"Failed: {msg[:200]}")
        ctx.store.save_schedule(fresh)
    return msg
