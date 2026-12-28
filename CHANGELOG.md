# Changelog

## 2.0.0-rc.3 (2026-12-28)

Release candidate. Not yet proven: Oracle 19c, and daily use on a Mac. See docs/PROJECT_STATUS.md.

### Corrected
- A login that Oracle refused is never tried again by a page, the diagnostics or a new database. Before, that could lock the account. Only the button *Test connection* tries again
- Started from PowerShell 7, the program no longer shows every schedule as *Missing*
- A restore under a new name no longer reports an error message for the user that the program created itself
- After moving a schema to a new name, the report explains why views can be broken that name the old schema in their text

### User Guide
- All 45 topics in English and Khmer. New: Explorer, users and tablespaces, monitoring
- A click on a picture opens it large. The list of topics can be hidden

### Files
- `release-metadata.json` says for each file how it is really signed

### Website
- Pages for features, installation, tutorials, downloads, privacy and the whole User Guide, in English and Khmer, made with React

## 2.0.0-rc.2 (2026-12-28)

Release candidate. Not yet proven: Oracle 19c, and daily use on a Mac. See docs/PROJECT_STATUS.md.

### macOS
- The same program for Macs with Apple Silicon (macOS 14 or newer) and Intel (macOS 15 or newer), as a DMG
- Passwords in the Keychain, schedules with launchd, the usual menus and folders of macOS
- Before a container is created, the processor of the image is compared with the computer. An image for another processor starts only when you choose emulation yourself

### User Guide
- **Help and Support > User Guide**: 42 topics with search, bookmarks and copy buttons, without internet. F1 opens the topic of the page
- Explanations of common Oracle errors, with steps that do not endanger data
- *Getting Started* shows what is ready on this computer and what comes next
- English, and the most important topics in Khmer
- A documentation website made from the same texts

### Files
- New file names, for example `TUFU-DB-Tools-2.0.0-rc.2-Windows-x64-Setup.exe`. Installing over 2.0.0-rc.1 works as an upgrade

## 2.0.0-rc.1 (2026-12-28)

Release candidate. Not yet proven: Oracle 19c. See docs/PROJECT_STATUS.md.

### Appearance
- Three styles: **Solid**, **Liquid Glass** and **Classic**, each in dark, light or following Windows. Page *Appearance* with accent colours, font, density, motion and glass settings
- Changing style, colours or language no longer rebuilds the window: open SQL sessions, scripts, results, forms and running jobs stay
- **Quick Create**: one page for a new database. The nine steps are under *Advanced options*
- Dashboard with containers, running jobs and an honest backup status; it adapts to narrow windows
- Environment of the connection is always visible in the header. Many more Khmer texts

### Data protection
- SQL Workspace: changing the connection with uncommitted changes asks Commit, Rollback or Cancel. A session is never closed while a statement runs, and an edited connection does not move or unprotect an open session
- Read-only connections are now refused inside the restore, drop, migration and SQL functions too
- A used database port is recognised also when Docker Desktop holds it
- Folder mappings that lie inside each other are refused; an existing database is only opened by an image of the same Oracle version
- A new database is called ready only after a real login. Otherwise the wizard says what is missing and can go on waiting
- Schedules: correct next run, real state from Windows, a lock against running twice, a repair button, and a notice when Windows would not start one

### Servers without Docker
- **Back up a database on another server** through the Oracle connection
- Encrypted connections (TLS). Without encryption the application asks before it sends a dump
- A copy goes on after the network failed

### Installation
- Setup EXE and MSI, a self-signed development signature, checksums, and release scripts
- Uninstalling removes the Windows tasks that start the program, and keeps everything else

### Other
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
