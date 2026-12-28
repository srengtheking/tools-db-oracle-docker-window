# Installers

| File | Made with | Source |
|---|---|---|
| `TUFU-DB-Tools-<version>-Windows-x64-Setup.exe` | Inno Setup 6.7.3 | `installer/TUFU-DB-Tools.iss` |
| `TUFU-DB-Tools-<version>-Windows-x64.msi` | WiX Toolset 3.14.1 | `installer/TUFU-DB-Tools.wxs` |

Both install the folder version of the program (it starts faster than the single file). Tools, once per computer:

```powershell
winget install --id JRSoftware.InnoSetup --version 6.7.3
```
```powershell
winget install --id WiXToolset.WiXToolset --version 3.14.1.8722
```

Then, after `build.bat`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-msi.ps1
```

## Behaviour of both

- Install for the current user, without administrator rights, in `%LOCALAPPDATA%\Programs\TUFU DB Tools`.
- For all users: `<file>-Setup.exe /ALLUSERS`, or from an administrator prompt `msiexec /i <file>.msi MSIINSTALLPERUSER=""`.
- Silent: `<file>-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART`, or `msiexec /i <file>.msi /qn`.
- A newer version is never replaced by an older one. The EXE and MSI refuse to install next to each other.
- Repair: start the Setup EXE again, or `msiexec /fa <file>.msi`.
- The Setup EXE waits while the program runs, so a backup is never interrupted. **Close the program yourself before you use the MSI.**
- **Uninstalling keeps** settings, saved passwords, schedules, logs, backups, and everything in Docker. It removes the Windows tasks that start this copy; after a new installation the program reports them and *Repair Windows task* creates them again.

## Rules

- Never change `AppId` in the `.iss` or `UpgradeCode` in the `.wxs`: Windows would not recognise an upgrade.
- An MSI knows numbers only: `2.0.0-beta.1` and `2.0.0` are the same version for it. Do not publish an MSI of a beta.
- Upgrading from `installer\install.ps1`: the Setup EXE replaces it in the same folder. Before the MSI, run `install.ps1 -Uninstall`.
