# Project status

Version 2.0.0-beta.1, 2026-12-26.

**How it was tested**: *Unit* = automated test without Docker or Oracle. *Live* = against a real Oracle 12.2.0.1 Standard Edition database, created for the test in Docker Desktop on Windows 11. *Screen* = the page was opened with real data and looked at, but its buttons were not all pressed. *Not tested* = written, never run for real.

| Area | State | Tested |
|---|---|---|
| Docker detection, images, containers, ports | Implemented | Unit, live (read), screen |
| Create container: image check, new database, password, connection | Implemented | Unit, live |
| Reuse an existing database in a new container | Implemented | Unit, live |
| Wizard screens | Implemented | Walked to the last step. Creation itself was tested through the same service code, not by pressing the last button |
| Windows dump folder mapping for a **new** container | Implemented | Unit only. Docker Desktop's sharing question was not answered during the tests |
| Folder mapping of an existing container | Implemented (version 1) | Live before version 2 |
| Pull, TAR import and export, tag, rename, limits, networks, volume create and remove | Implemented | Partly unit, **not tested live** |
| Connections, explorer, users, tablespaces, SQL workspace, health, character set, sessions | Implemented | Live, screen |
| Backup: schema and table, GZIP, split files, cancel | Implemented | Unit, live |
| Backup: complete full database | Implemented | Started and cancelled live, **not run to the end** |
| Backup: ZIP, Oracle compression, parallel, encryption | ZIP and compression implemented; parallel refused by Standard Edition (message checked); encryption not started | Not tested live |
| Restore: rename schema, keep other dumps, no DBA | Implemented | Unit, live |
| Restore: replace, truncate, drop schema first, remap tablespace and datafile | Implemented | Unit only |
| Schema migration with comparison | Implemented | Unit, live within one database. Between two containers or versions: not tested |
| Scheduler: run, retries, retention | Implemented | Unit, live |
| Scheduler: registration in Windows Task Scheduler | Implemented | Command checked by unit test, **never registered for real** |
| Restore to a database on another server (upload, import, cancel, clean-up) | Implemented | Unit, live over the network port of a 12.2 test database on this computer; not on a real second server |
| Job history, notifications, logs, diagnostics | Implemented | Unit, screen |
| Windows Credential Manager | Implemented | Live |
| Import of version 1 settings | Implemented | Unit |
| EXE | Implemented | Built with `build.bat`; every page opened; real login from the EXE |
| Installer script | Implemented | Installed and removed in a test folder |
| Khmer interface | Partial: navigation and common words | Needs review by a native speaker |

In all live tests the dump files were moved with `docker cp`, because no new Windows folder could be mapped (see above).

## Not proven

- **Oracle 19c**: no 19c image was on the test computer. The code has no 12c-only path, but it has never run against 19c.
- Windows 10, computers with 8 GB memory, WSL2-based Docker Desktop.
- Dumps of several gigabytes and databases with thousands of objects.

## Known limits

- Backup, schedules and migration need a container on this computer. For a database on another server, only restore works.
- Restore to another server: no drop-schema-first, no datafile remap, no filters with object names. The dump travels over the normal, usually unencrypted, Oracle connection.
- Cancelling while the server reads the contents of a dump can leave the job stopping for about a minute.
- No RMAN and no point-in-time recovery.
- The EXE is not signed: SmartScreen can warn.
- A database whose files are inside its container (as with version 1's setup instructions) is only protected by warnings. Move it to a volume: full backup, new container, restore.

## Remaining tasks

1. Answer Docker's sharing question and run `integration_live.py attach` and `run` with a real folder.
2. Repeat the live test with a 19c image (`TUFU_IT_IMAGE`).
3. Register one schedule and let Windows run it.
4. Test the parts marked "not tested live".
5. Review and complete the Khmer translation.
6. Sign the EXE.
