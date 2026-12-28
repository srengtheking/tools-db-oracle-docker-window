# Instructions for coding agents

TUFU DB Tools: a desktop application for Windows and macOS, for Oracle databases in Docker and on servers. Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) first and [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for what is proven and what is not.

## Commands

- Run: `python main.py`
- Tests: `python -m unittest discover -s tests`
- Build: `build.bat` in the root folder (`build.bat nopause` in scripts). Never a manual PyInstaller command
- Build on a Mac: `bash scripts/build-macos.sh`. Website: `python scripts/build-site.py`, then `npm run build` in `web/`
- Live test on a throwaway database: [docs/TESTING.md](docs/TESTING.md)

## Security rules

- Never show unmasked passwords in GUI logs, command previews or log files. Call `logger.register_secret()` for every password.
- Never put a password in a command line, `config.json`, a template, an export or Git. Use standard input and `ctx.config`.
- Never put user input into SQL or a shell without `app/security/validate.py`. Use bind variables. Call Docker with argument lists only.
- New containers listen on `127.0.0.1` unless the user chooses otherwise.

## Data protection rules

- Never create a database in storage that is not empty.
- Removing a container must never remove volumes or folders, and must never use force.
- Dropping, truncating or replacing needs a confirmation that names the target; losing a schema or database needs the typed name.
- Never grant DBA, drop a schema, change a character set, or delete archive logs and datafiles on your own.
- Retention may only delete files that match the schedule's own prefix, and only after a successful backup.
- Never repeat a refused password automatically. Everything automatic uses `oracle_service.check`; only buttons use `oracle_service.test`.
- Read-only connections are enforced in the service functions (`oracle_service.guard_change`), not only in the interface.

## Conventions

- No Docker or SQL logic in `app/ui`. No Qt in `app/services`, `app/core`, `app/security`.
- Nothing slow on the UI thread: `Page.run` or `ctx.jobs.submit`.
- Colours only from `theme.C`; anything that depends on the look goes through `theme.tint` or `theme.bind`, because the look changes while widgets live ([docs/THEME_MANAGER.md](docs/THEME_MANAGER.md)). Never create widgets again to change a look or language. New buttons through `button()`; tables through `DataTable`. Read [docs/UX_UI_DESIGN.md](docs/UX_UI_DESIGN.md) before changing a page: few buttons, rare options closed, no empty pages.
- Show a percentage only if it was measured. Say "unknown" when something could not be read.
- Error messages say what happened and what to do next, in simple English.
- A SQL session belongs to the connection it was opened with. Never close it, commit it or move it to another database without the user's answer.
- Text in `t("...")` can be translated in `app/ui/i18n.py`.

- Everything that differs between Windows and macOS belongs in `app/system` ([docs/CROSS_PLATFORM.md](docs/CROSS_PLATFORM.md)). No `os.name` or `sys.platform` elsewhere. If a password store is missing, keep passwords in memory only.
- After changing a page, correct its topic in `guide/en` ([docs/USER_GUIDE.md](docs/USER_GUIDE.md)). The website uses the same texts: run `python scripts/build-site.py` and commit `web/content`. Never edit `web/content` by hand; the look is in `web/src`.
- Never publish the website, a tag or a release without the owner's approval.

## Keep what works

- The `*_manager.py` files are the version 1 engine and still do every backup and restore. Extend them; do not rewrite them.
- `python main.py --classic` must keep starting. The version 1 `config.json` must stay importable and must not be modified.
- After changing the engine, run the live test. Unit tests cannot prove Data Pump behaviour.
- After adding a dependency, build the EXE: its hidden start finds modules that PyInstaller missed.
- Do not call something finished unless it was tested. Update PROJECT_STATUS.md with how it was tested.
