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
| `test_remote_restore.py` | Restore to another server |
| `test_ui.py` | Interface without a visible window |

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
- `clean` deletes only the test container, its volume and `.integration`.
- `TUFU_IT_IMAGE` selects another image, for example a 19c image.

**Never point these tests at a real database.**
