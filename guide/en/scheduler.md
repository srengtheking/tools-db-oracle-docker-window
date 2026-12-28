---
title: Automatic backups
summary: Daily, weekly or monthly, also while the program is closed.
category: backup
order: 5
open: scheduler
pages: scheduler
related: backup,restore
keywords: schedule task scheduler launchd cron nightly retention automatic
---
![The Schedules page](schedules.jpg)

## Create a schedule

1. Open **Schedules** and press **New schedule**.
2. Choose the connection. It must have a container on this computer.
3. Choose the repetition, the time, and what to back up.
4. **Keep the newest**: how many backups of this schedule stay. `0` keeps all.
5. Press **Save schedule**, then **Run now** to test it once.

The backups go to the dump folder of the connection. Their names start with `SCHED_`.

## What must be true at that time

- The computer is on and you are signed in.
- Docker and the container are running.
- The password is saved.

::: windows
**Windows Task Scheduler** starts the backup. The task is in the folder `TUFU-DEV`. If the program was moved or updated, the page can say *Missing* or *Program moved*: press **Repair Windows task**.
:::

::: macos
**launchd** starts the backup. If the Mac was asleep, it runs after waking up. It does not run while you are signed out. After an update of the program, press *Run now* once: macOS may ask whether it may read the password, and nobody could answer that at night.
:::

## Retention

Old backups are deleted only after a new one was made **and could be read**. Only files of this schedule are ever deleted. If the backup fails, nothing is deleted.

## Look at the results

**History** opens *Job History*. The dashboard shows the last backup. Look at it from time to time: a schedule that fails silently is worse than none.
