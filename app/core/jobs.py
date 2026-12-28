"""Background jobs: one thread per job, a limit on heavy ones, and a persistent history."""

import json
import os
import subprocess
import threading
import time
import traceback
import uuid
from collections import deque
from typing import Any, Callable, Dict, List, Optional

from app.core.store import Store
from app.logger import logger

PENDING, VALIDATING, RUNNING, WAITING = "Pending", "Validating", "Running", "Waiting"
COMPLETED, WARNINGS, FAILED = "Completed", "Completed with warnings", "Failed"
CANCELLED, INTERRUPTED = "Cancelled", "Interrupted"
ACTIVE = (PENDING, VALIDATING, RUNNING, WAITING)


class JobCancelled(Exception):
    pass


class JobFailed(Exception):
    """A failure with a message meant for the user (no traceback needed)."""


class Job:
    def __init__(self, name: str, kind: str, meta: Optional[Dict[str, Any]] = None):
        self.id = uuid.uuid4().hex[:12]
        self.name, self.kind, self.meta = name, kind, meta or {}
        self.state, self.operation, self.error = PENDING, "", ""
        self.started, self.ended = time.time(), None
        self.progress: Optional[float] = None   # None = cannot be measured
        self.warnings = False
        self.result: Any = None
        self.stop_event = threading.Event()
        self.lines: deque = deque(maxlen=5000)
        self.total = 0   # lines written so far, including those dropped from the buffer
        self._notify: Callable[["Job", str], None] = lambda job, what: None

    @property
    def active(self) -> bool:
        return self.state in ACTIVE

    def _append(self, line: str):
        self.lines.append(line)
        self.total += 1

    def log(self, line: str):
        self._append(logger.scrub(line))
        self._notify(self, "log")

    def status(self, operation: str, progress: Optional[float] = None, state: str = RUNNING):
        self.operation, self.progress, self.state = operation, progress, state
        self._append(f"--- {logger.scrub(operation)}")
        self._notify(self, "status")

    def warn(self, message: str):
        self.warnings = True
        self.log(f"WARNING: {message}")

    def check_cancel(self):
        if self.stop_event.is_set():
            raise JobCancelled()

    def row(self) -> Dict[str, Any]:
        return {"id": self.id, "name": self.name, "kind": self.kind, "state": self.state,
                "operation": self.operation, "started": self.started, "ended": self.ended,
                "progress": self.progress, "error": self.error, "log": "\n".join(self.lines),
                "pid": os.getpid(), "meta": json.dumps(self.meta, default=str)}


def _pid_alive(pid: int) -> bool:
    """True when a process with this id is one of ours (python or the packaged exe)."""
    if not pid:
        return False
    if pid == os.getpid():
        return True
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False
    return f'"{pid}"' in out and ("python" in out or "tufu" in out)


class JobManager:
    def __init__(self, store: Store, heavy_limit: int = 2):
        self.store = store
        self._heavy = threading.Semaphore(heavy_limit)
        self._jobs: Dict[str, Job] = {}
        self._listeners: List[Callable[[Job, str], None]] = []

    def subscribe(self, fn: Callable[[Job, str], None]):
        self._listeners.append(fn)

    def _notify(self, job: Job, what: str):
        for fn in list(self._listeners):
            try:
                fn(job, what)
            except Exception:
                pass

    def reconcile(self) -> int:
        """Jobs left active by a process that is gone did not finish: mark them Interrupted."""
        count = 0
        for row in self.store.jobs(1000):
            if row["state"] in ACTIVE and row["id"] not in self._jobs and not _pid_alive(row["pid"]):
                self.store.execute(
                    "UPDATE jobs SET state=?, ended=?, error=? WHERE id=?",
                    (INTERRUPTED, time.time(), "The application closed before this job finished.", row["id"]))
                count += 1
        return count

    def active(self) -> List[Job]:
        return [j for j in list(self._jobs.values()) if j.active]

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def cancel(self, job_id: str):
        job = self._jobs.get(job_id)
        if job and job.active:
            job.log("Stop requested by the user.")
            job.stop_event.set()

    def submit(self, name: str, kind: str, fn: Callable[[Job], Any], heavy: bool = True,
               meta: Optional[Dict[str, Any]] = None,
               on_done: Optional[Callable[[Job], None]] = None) -> Job:
        job = Job(logger.scrub(name), kind, meta)
        job._notify = self._notify
        self._forget()
        self._jobs[job.id] = job
        self.store.save_job(job.row())
        threading.Thread(target=self._run, args=(job, fn, heavy, on_done), daemon=True,
                         name=f"job-{job.kind}").start()
        self._notify(job, "status")
        return job

    def _forget(self, keep: int = 50):
        """Logs of finished jobs are in the history; only the newest stay in memory."""
        old = [j.id for j in list(self._jobs.values()) if not j.active]
        for i in old[:-keep]:
            self._jobs.pop(i, None)

    def _run(self, job: Job, fn, heavy, on_done):
        held = False
        try:
            if heavy:
                while not self._heavy.acquire(timeout=0.3):
                    if job.state != WAITING:
                        job.status("Waiting for another heavy job to finish", state=WAITING)
                    job.check_cancel()
                held = True
            job.check_cancel()
            job.state = RUNNING
            self.store.save_job(job.row())
            job.result = fn(job)
            job.state = CANCELLED if job.stop_event.is_set() else (WARNINGS if job.warnings else COMPLETED)
        except JobCancelled:
            job.state = CANCELLED
        except JobFailed as e:
            job.state = CANCELLED if job.stop_event.is_set() else FAILED
            job.error = logger.scrub(str(e))
        except Exception as e:
            job.state = CANCELLED if job.stop_event.is_set() else FAILED
            job.error = logger.scrub(f"{type(e).__name__}: {e}")
            logger.error(f"Job '{job.name}' failed:\n{traceback.format_exc()}")
        finally:
            if held:
                self._heavy.release()
            job.ended = time.time()
            if job.error:
                job._append(f"ERROR: {job.error}")
            if job.state in (COMPLETED, WARNINGS):
                job.progress = 100
            try:
                self.store.save_job(job.row())
            except Exception as e:
                logger.error(f"Could not save job history: {e}")
            if on_done:
                try:
                    on_done(job)
                except Exception as e:
                    logger.error(f"Job callback failed: {e}")
            self._notify(job, "done")
