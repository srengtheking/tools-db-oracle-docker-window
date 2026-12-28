# Architecture

Python 3.10+, PySide6 (Qt Widgets), python-oracledb (thin mode), the Docker command line, SQLite, PyInstaller. Windows and macOS: [CROSS_PLATFORM.md](CROSS_PLATFORM.md).

```
main.py            start, --classic, --run-schedule ID, --self-test FILE, --release-schedules (used by the uninstallers)
app/
  ui/              what the user sees. No Docker or SQL logic
    main_window.py   header, sidebar (NAV), pages (PAGES, created on first use), status bar
    widgets.py       Page, DataTable, Dialog, JobPanel, confirm_typed, confirm_sql ...
    theme.py glass.py i18n.py   colours, icons, Liquid Glass, translations
    pages/           one class per screen
  services/        logic, no Qt
    docker_service   engine, images, containers, volumes, networks
    container_spec   describe, check and preview a new container
    provision        create the container, wait for the database, set the password
    oracle_service   connections, explorer, users, tablespaces, health, SQL workspace
    host             memory, processor and look of Windows; "unknown" when it cannot be read
    guide            the User Guide, also used by the website
    migration scheduler dumpfiles export diagnostics
  system/          everything that differs between Windows and macOS
  core/            paths, settings, SQLite store, background jobs, AppContext
  security/        validation of names and passwords, Credential Manager, Keychain
  *_manager.py     version 1 engine: Data Pump, SQL*Plus, folder mapping. Still used
  gui.py           version 1 Tk interface (python main.py --classic, source only)
guide/             texts of the User Guide: USER_GUIDE.md
website/           the rest of the website: WEBSITE.md
```

## Rules of the design

- **AppContext** holds the shared objects. Pages get `self.ctx` and `self.win`.
- **Nothing slow runs on the UI thread.** Short reads use `Page.run(work, show)`. Work the user should follow or cancel uses `ctx.jobs.submit(...)` and a `JobPanel`.
- **Jobs**: one thread each. Heavy jobs (backup, restore, create) are limited to 1, 2 or 4 at a time by the performance mode. State and log are kept in SQLite. A job whose process disappeared becomes *Interrupted* at the next start.
- **Docker** is called with argument lists, never through a shell on Windows. The Docker SDK is not used: the command line is always installed with Docker Desktop and adds nothing to the EXE.
- **Restore to another server** (`services/remote_restore.py`) uses neither Docker nor a shared folder: UTL_FILE writes the dump through the python-oracledb connection and DBMS_DATAPUMP imports it. `services/remote_backup.py` is the way back.
- **Appearance** changes in place; see [THEME_MANAGER.md](THEME_MANAGER.md).
- **Oracle** is reached in two ways: python-oracledb over the published port (browsing, SQL, monitoring), and `docker exec` for SQL*Plus and Data Pump (backup, restore), because dump files live on the database server.

## Files on the computer

`%LOCALAPPDATA%\TUFU-DEV\TUFU DB Tools`, on a Mac `~/Library/Application Support/TUFU-DEV/TUFU DB Tools` (override: `TUFU_DATA_DIR`)

| File | Content |
|---|---|
| `config.json` | Connection profiles, same format as version 1, without passwords |
| `settings.json` | Appearance, language, performance mode ... |
| `tufu.db` | Jobs, schedules, SQL history |
| `logs\` | Daily logs, passwords masked |

On the first start, a version 1 `config.json` next to the program is imported and left unchanged.
