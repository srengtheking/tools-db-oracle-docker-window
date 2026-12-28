# Building the EXE

```powershell
.\build.bat
```

Installs the requirements, runs the tests, builds from `build\TUFU-DB-Tools.spec`, and starts the EXE hidden to open every page. The build fails if any step fails. Use `.\build.bat nopause` in scripts.

| Result | Use |
|---|---|
| `dist\TUFU-DB-Tools.exe` | One portable file. Windows unpacks and scans it at every start: 8 to 15 seconds on the test computer |
| `dist\TUFU-DB-Tools\` | The same program as a folder, for `installer\install.ps1`. Starts much faster. Keep `_internal` next to the EXE |

- `guide/` is packed too, so the help works without internet.
- No `config.json` is copied: version 1's script put your passwords next to the EXE.
- Other files in `dist` are left alone.
- The version comes from `app/__init__.py`.
- python-oracledb is compiled, so PyInstaller cannot see its imports: they are listed in the spec. On Python 3.15 `python3t.dll` is added by hand. The hidden start in step 4 finds such problems.
- To prove a real login from the EXE, set `TUFU_SELFTEST_PROFILE` to a JSON file of a **test** database.
- `build\OracleDBTool.spec` is the version 1 build and is kept for reference only.
