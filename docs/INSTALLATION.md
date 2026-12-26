# Installation

Needs Windows 10 or 11 (64-bit) and Docker Desktop. No Oracle Client and no Python are needed for the EXE.

1. Copy `TUFU-DB-Tools.exe` to any folder and start it. Windows SmartScreen can warn, because the file has no code signature.
   The single file needs several seconds to start, because Windows unpacks it each time.
2. Recommended for daily use: install it. It starts faster, gets shortcuts and needs no administrator rights. After `build.bat`:

   ```powershell
   powershell -ExecutionPolicy Bypass -File installer\install.ps1
   ```

   Remove it with `-Uninstall`. Settings, saved passwords, schedules, backups and Docker data are kept.

## Upgrading from Oracle Docker DB Tool (1.x)

Put the new EXE next to the old `config.json` and start it once. Your profiles are imported and the passwords go to Windows Credential Manager. **The old `config.json` is not changed and still holds the passwords in plain text: delete it when you no longer need version 1.**

## From source

```powershell
pip install -r requirements.txt
```
```powershell
python main.py
```

`python main.py --classic` opens the version 1 interface.

## Memory

Oracle needs at least 2 GB for each running container. On an 8 GB computer run one database at a time and use *Settings > Performance mode > Low Resource*.
