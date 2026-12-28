# Changelog

## Unreleased

- **Restore to a database on another server**: the dump is uploaded through the Oracle connection, so no shared folder is needed
- The menu no longer folds, and the "More" menus are gone: every action is a visible button
- A connection marked read-only now refuses all changes of the application, also when it is not a production connection

## 2.0.0-beta.1 (2026-12-26)

The application is now **TUFU DB Tools**, with a new interface. The version 1 interface still runs from source with `python main.py --classic`.

### New
- PySide6 interface with dark and light themes, English and partial Khmer
- Create Oracle Container wizard that reuses local images, checks everything first and connects at the end
- Simple menu with six groups, a dashboard that names the next step, and rare options kept in closed sections
- Containers, images (TAR import and export, pull), volumes, networks, resource monitor
- Database explorer, users, tablespaces, SQL workspace, health, character set, sessions, archive log, performance
- Schema migration with row count comparison, backup scheduler with retention, job history, error diagnostics
- Backup options: content, parallel, split files, include, exclude, version. Restore options: rename, content, SQL file

### Security fixes
- Passwords moved from `config.json` to Windows Credential Manager
- Passwords are no longer on the command line of SQL*Plus and Data Pump
- Schema and table names can no longer run shell commands in the container
- `build.bat` no longer copies `config.json`, with its passwords, next to the EXE
- A refused password is not sent again automatically, so the account is not locked

### Fixed
- Restoring `X.DMP.gz` overwrote and then deleted an existing `X.DMP`
- A compressed backup is verified before the original dump is deleted
- Cancel stops the Data Pump job inside Oracle, not only the window
- If dropping a schema fails, the import does not start
- Failure messages contain Oracle's own error text

### Changed
- **A schema created by a restore no longer gets the password `123` and the DBA role.** It gets the password you enter, or a random one, and no DBA unless you choose it
- Existing tables are skipped by default in a restore
- Settings and logs are in `%LOCALAPPDATA%\TUFU-DEV\TUFU DB Tools`. A version 1 `config.json` is imported once and not changed
- The EXE is `TUFU-DB-Tools.exe` (about 36 MB; version 1 was 13 MB). The build also makes a folder version that starts faster

## 1.x

Oracle Docker DB Tool: Tkinter interface, backup, restore, profiles, automatic dump folder mapping.
