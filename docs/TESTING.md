# Testing

## Unit and interface tests

```powershell
python -m unittest discover -s tests
```

They need no Docker and no Oracle, and use a temporary data folder and an in-memory password store. Import `helpers` first in every test file: it sets this up.

| File | Content |
|---|---|
| `test_core.py` | Version 1 tests |
| `test_v2.py` | Services, security, jobs, scheduler, container configuration |
| `test_appearance.py` | Styles, live switching without losing work, contrast, settings of older versions |
| `test_sql_session.py` | Uncommitted changes, connection changes, protection |
| `test_login.py` | A refused login is never repeated automatically |
| `test_remote_restore.py` | Restore to another server |
| `test_release.py` | One version everywhere, signatures and metadata, installer and workflow rules, no secrets in Git |
| `test_guide.py` | User Guide: links, search, F1, first steps, languages |
| `test_platform.py` | Rules of Windows and macOS, on every computer. Real Keychain and launchd only on a Mac |
| `test_site.py` | Website: content, languages, downloads, safe generation, settings for Vercel, fixed package versions. The finished pages are checked with `build-site.py --check-pages web/dist` |
| `test_ui.py` | Interface without a visible window |

`ci.yml` runs them on Windows, Apple Silicon and Intel, and there it also installs and removes both Windows installers. What a person must check: [ACCEPTANCE.md](ACCEPTANCE.md).

`test_live.py` is from version 1 and talks to the container of your own profile. Read it before you run it.

## Live test with a throwaway database

Creates its own container `tufu-it-oracle` and volume `tufu-it-oracle-data`. It never touches other containers. Needs about 3 GB of free memory and 10 minutes.

```powershell
python tests\integration_live.py create
```
```powershell
python tests\integration_live.py attach
```
```powershell
python tests\integration_live.py run
```
```powershell
python tests\integration_live.py clean
```

- `create` makes a new database. `attach` removes the container and opens the same database in a new one with a Windows dump folder.
- `attach` needs a **Yes** to Docker Desktop's folder sharing question. With `TUFU_IT_NO_FOLDER=1` it uses no Windows folder; `run` then moves the files with `docker cp`, so the folder mapping itself is not tested.
- `run` takes about 6 minutes. `remote` and `network` repeat only the checks for another server; `network` also cuts the connection on purpose and checks TLS.
- `schedule` lets Windows Task Scheduler start one backup of the test database, and removes the task and its password entry again.
- `full` makes a full backup to the end, tries every compression, and sends 2 GB there and back. Needs the mapped folder of `attach` and 7 GB on the disk.
- `pair` makes a second database in a second container and moves a schema from one to the other. `TUFU_IT_IMAGE2` selects its image, for example 19c. Needs 3 GB more memory.
- `python scripts\make-screenshots.py` takes the pictures of the documentation from this database.
- `clean` deletes only the test containers, their volumes and `.integration`.
- `TUFU_IT_IMAGE` selects another image, for example a 19c image.

**Never point these tests at a real database.**
