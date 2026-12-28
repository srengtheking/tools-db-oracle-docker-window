# Project status

Version 2.0.0-rc.1, 2026-12-28.

**How it was tested**: *Unit* = automated test without Docker or Oracle. *Live* = against a real Oracle 12.2.0.1 Standard Edition database, created for the test in Docker Desktop on Windows 11. *Screen* = the page was rendered and looked at. *Not tested* = written, never run for real.

| Area | State | Tested |
|---|---|---|
| Docker detection, images, containers, ports | Implemented | Unit, live (read), screen |
| Create container: image check, new database, password, login | Implemented | Unit, live |
| Reuse an existing database in a new container | Implemented | Unit, live |
| Windows dump folder of a new container, with spaces and Khmer letters in its name | Implemented | Unit, live |
| Quick Create, readiness stages, *Continue waiting* | Implemented | Unit, screen. Creation itself was tested through the same service code, not by pressing the button |
| Pull, TAR import and export, tag, rename, limits, networks, volume create and remove | Implemented | Partly unit, **not tested live** |
| Solid, Liquid Glass and Classic in dark, light and system mode; change without losing work | Implemented | Unit (nine combinations), screen. Mica title bar: not tested by a person |
| Connections, explorer, users, tablespaces, health, character set, sessions | Implemented | Live, screen |
| SQL Workspace: own sessions, commit questions, read-only protection | Implemented | Unit, live (transactions, read-only) |
| Encrypted connection (TLS), check of certificate and server name | Implemented | Live through a TLS relay in front of the test database; **not** against a TCPS listener of Oracle |
| Backup: schema and table, GZIP, split files, cancel | Implemented | Unit, live |
| Backup: complete full database | Implemented | Started and cancelled live, **not run to the end** |
| Backup: ZIP, Oracle compression, parallel | Implemented | Parallel is refused by Standard Edition (message checked). Rest not tested live |
| Backup encryption | Not started | |
| Restore: rename schema, keep other dumps, no DBA | Implemented | Unit, live |
| Restore: replace, truncate, drop schema first, remap tablespace and datafile | Implemented | Unit only |
| Another server: backup and restore, cancel, clean-up, going on after a broken network | Implemented | Unit, live with a 23 MB dump over a relay that cut the connection; not on a real second server |
| Schema migration with comparison | Implemented | Unit, live within one 12.2 database. **12c to 19c and between two containers: not tested** |
| Scheduler: run, lock, retention | Implemented | Unit, live |
| Scheduler: Windows starts the backup at the planned time | Implemented | Live: registered, started by Windows at the planned minute, backup completed. Run from source, not from the EXE |
| Job history, notifications, logs, diagnostics | Implemented | Unit, screen |
| Windows Credential Manager | Implemented | Live |
| Settings of version 1 and of the beta | Implemented | Unit, self-test of the EXE |
| EXE, portable and folder | Implemented | Built with `build.bat`; portable file and folder version: every page and all styles opened, settings of an older version read, real login to the test database. Idle on the test computer: 90 to 100 MB memory, below 1% of one processor |
| Setup EXE and MSI | Implemented | Per user, silent, on Windows 11: install, start, repair (MSI), upgrade, refused downgrade, refusing to install next to each other, uninstall; settings unchanged. Not tested: for all users, clicking through the pages, upgrade from `install.ps1`, removal of Windows tasks at uninstall |
| Development signature | Implemented | Portable EXE, Setup EXE and MSI signed and checked. Changed, unsigned and self-signed-as-production files are refused |
| GitHub workflows | Written | Syntax and rules checked by unit tests. **Never run on GitHub** |
| Khmer interface | Navigation, buttons, fields, columns; long explanations in English | Unit, screen. Needs review by a native speaker |

## Not proven

- **Oracle 19c**: no 19c image was on the test computer. The code has no 12c-only path, but it has never run against 19c.
- Windows 10, computers with 8 GB memory, WSL2-based Docker Desktop.
- Dumps of several gigabytes and databases with thousands of objects.
- A signature from a public certificate authority.

## Known limits

- Schedules and migration need a container on this computer.
- Another server: no drop-schema-first, no datafile remap, no split files, no filters with object names. An uploaded dump is checked by size and by Data Pump, not by a checksum. If the network fails while Oracle imports or exports, the job stops.
- Cancelling while the server reads the contents of a dump can leave the job stopping for about a minute.
- No RMAN and no point-in-time recovery.
- Self-signed releases: Windows says *unknown publisher*.
- Read-only connections protect against mistakes in this application. They are not a security boundary; use an account with few rights.
- A database whose files are inside its container (as with version 1's setup instructions) is only protected by warnings. Move it to a volume: full backup, new container, restore.

## Remaining tasks

1. Repeat the live test with a 19c image (`TUFU_IT_IMAGE`), and migrate 12c to 19c.
2. Install for all users, and click through both installers once.
3. Test the parts marked "not tested live".
4. Review of the Khmer texts by a native speaker.
5. Create the `release` environment on GitHub and run both workflows once.
