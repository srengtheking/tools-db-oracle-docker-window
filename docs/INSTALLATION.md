# Installation on Windows

For a Mac: [INSTALLATION_MACOS.md](INSTALLATION_MACOS.md).

Needs Windows 10 or 11 (64-bit). Docker Desktop is needed only for databases on this computer. No Oracle Client and no Python are needed for the EXE.

| File | For |
|---|---|
| `TUFU-DB-Tools-<version>-Windows-x64-Setup.exe` | Most people. No administrator rights needed; starts quickly |
| `TUFU-DB-Tools-<version>-Windows-x64.msi` | Companies that distribute software |
| `TUFU-DB-Tools-<version>-Windows-x64-Portable.exe` | No installation. Needs several seconds to start, because Windows unpacks it each time |

Install either the Setup EXE or the MSI, not both. Options: [BUILD_MSI.md](BUILD_MSI.md). Windows can warn about an unknown publisher: see [CODE_SIGNING.md](CODE_SIGNING.md). Compare the file with `SHA256SUMS.txt` of the release:

```powershell
Get-FileHash .\TUFU-DB-Tools-2.0.0-Windows-x64-Setup.exe
```

Uninstalling keeps settings, saved passwords, schedules, backups and all Docker data.

Developers can also install a build with `installer\install.ps1` (`-Uninstall` removes it).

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
