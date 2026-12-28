# Project status

Version 2.0.0-rc.3, 2026-12-28. Published on GitHub as a pre-release; the latest stable version is still v1.0.0.

| Platform | State |
|---|---|
| Windows 11 x64 | Tested, with Oracle 12.2. Details below |
| macOS 15, Apple Silicon | On GitHub's Macs: all tests, with the real Keychain and launchd; application and DMG built; program started from the DMG and every page opened. **Not used by a person, not with Docker or Oracle** |
| macOS 15, Intel | The same as Apple Silicon |
| Oracle 19c | **Never tested** |

For rc.3 on Windows: 273 automated tests (2 of them only run on a Mac and were skipped), and the live test again: 51 of 51. New live tests: 9 of 9 for the full backup, all compressions and a 2 GB dump, 7 of 7 between two containers.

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
| Backup: complete full database | Implemented | Live: 1.9 GB in five and a half minutes, file checked, one schema restored out of it. Restoring a complete full backup: **not tested** |
| Backup: GZIP, ZIP, Oracle compression, metadata compression, parallel | Implemented | Live, each one restored and compared. Standard Edition has no Oracle compression: the program then used GZIP. Parallel is refused by Standard Edition (message checked) |
| Dump of 2 GB | Implemented | Live: backup 30 seconds, restore under a new name, every row the same |
| A refused login is not repeated | Implemented | Unit: counts the real connection attempts of each page and service |
| Backup encryption | Not started | |
| Restore: rename schema, keep other dumps, no DBA | Implemented | Unit, live |
| Restore: replace, truncate, drop schema first, remap tablespace and datafile | Implemented | Unit only |
| Another server: backup and restore, cancel, clean-up, going on after a broken network | Implemented | Unit, live with a 23 MB dump over a relay that cut the connection; not on a real second server |
| Schema migration with comparison | Implemented | Unit, live within one 12.2 database and between two containers with 12.2 (tables, Khmer text, CLOB, BLOB, view, function, sequence). **12c to 19c: not tested** |
| Scheduler: run, lock, retention | Implemented | Unit, live |
| Scheduler: Windows starts the backup at the planned time | Implemented | Live: registered, started by Windows at the planned minute, backup completed. rc.2: started from the packaged program, not repeated for rc.3 |
| User Guide, F1, search, bookmarks, large pictures, first steps | Implemented | Unit, screen (English and Khmer). Khmer texts: **not read by a native speaker** |
| Processor of image and computer, emulation only by choice | Implemented | Unit. Emulation itself: **not tested** |
| macOS: Keychain, launchd, folders, menus | Implemented | Unit on GitHub's Macs, with the real Keychain and launchd. The visible program, menus and first start: **not tested** |
| macOS: application and DMG | Implemented | Built on GitHub for both processors; ad-hoc signature and DMG checked, self-test from the mounted DMG. Installing by hand and Gatekeeper: **not tested** |
| Website for Vercel, with React | Implemented, **not published** | Unit; every page opened in a real browser on this computer, light, dark, Khmer and phone size. Never on Vercel itself |
| Job history, notifications, logs, diagnostics | Implemented | Unit, screen |
| Windows Credential Manager | Implemented | Live |
| Settings of version 1 and of the beta | Implemented | Unit, self-test of the EXE |
| EXE, portable and folder | Implemented | rc.3: built with `build.bat`; portable file and folder version: every page and all styles opened, settings of an older version read, real login to the test database. Idle on the test computer: 90 to 100 MB memory, below 1% of one processor |
| Setup EXE and MSI | Implemented | Per user, silent, on Windows 11: install, start, repair (MSI), upgrade, refused downgrade, refusing to install next to each other, uninstall; settings unchanged. rc.3 also replaced a real installation of rc.2, with both installers. Uninstalling removes the Windows task of its own copy and no other. For all users: on GitHub's Windows Server 2022, install, start and remove. Not tested: clicking through the pages, upgrade from `install.ps1` |
| Development signature | Implemented | Portable EXE, Setup EXE and MSI signed and checked. Changed, unsigned and self-signed-as-production files are refused |
| GitHub: `ci.yml` | Implemented | Passed for rc.3: tests on Windows and Macs, both installers for one user and for all users, website |
| GitHub: `release.yml` | Implemented | Its parts run in `ci.yml` for every push. The workflow itself ran for rc.3: draft with the Mac files; the signed Windows files were added by hand, and a fresh download matched all checksums |
| GitHub: `pages.yml` | Written | Its build was done on this computer. **Never run** |
| Khmer interface | Navigation, buttons, fields, columns; long explanations in English | Unit, screen. Needs review by a native speaker |

## Not proven

- **Oracle 19c**: no 19c image was on the test computer. The code has no 12c-only path, but it has never run against 19c.
- Windows 10, computers with 8 GB memory, WSL2-based Docker Desktop.
- Dumps larger than 2 GB, and databases with thousands of objects.
- A signature from a public certificate authority.
- macOS in the hands of a person, and with Docker or an Oracle database. What a person must check there: [ACCEPTANCE.md](ACCEPTANCE.md).

## Known limits

- Schedules and migration need a container on this computer.
- Another server: no drop-schema-first, no datafile remap, no split files, no filters with object names. An uploaded dump is checked by size and by Data Pump, not by a checksum. If the network fails while Oracle imports or exports, the job stops.
- Cancelling while the server reads the contents of a dump can leave the job stopping for about a minute.
- No RMAN and no point-in-time recovery.
- Windows says *unknown publisher*; macOS asks for approval at the first start. The Mac files are not notarized.
- Oracle images for Intel on Apple Silicon: [APPLE_SILICON.md](APPLE_SILICON.md).
- Read-only connections protect against mistakes in this application. They are not a security boundary; use an account with few rights.
- A database whose files are inside its container (as with version 1's setup instructions) is only protected by warnings. Move it to a volume: full backup, new container, restore.

## Remaining tasks

1. Repeat the live test with a 19c image (`TUFU_IT_IMAGE`), and migrate 12c to 19c.
2. Click through both installers once.
3. Test the parts marked "not tested live".
4. Review of the Khmer texts by a native speaker.
5. Let the owner of a Mac do the list in [ACCEPTANCE.md](ACCEPTANCE.md).
6. Protect the `release` environment on GitHub with yourself as reviewer: [RELEASE_PROCESS.md](RELEASE_PROCESS.md).
7. Connect the repository to Vercel: [web/README.md](../web/README.md).
