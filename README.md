# TUFU DB Tools

**Oracle Management Studio** by TUFU-DEV. A desktop application to create, manage, back up and restore Oracle databases, in Docker on your computer or on a server. For Oracle 12c and 19c, on Windows and macOS.

No Oracle Client, no Python, no cloud, no paid service.

![Dashboard](docs/images/dashboard.png)

> Version 2.0.0-rc.3, a release candidate. See [what is tested and what is not](docs/PROJECT_STATUS.md) before using it on important data.

## Computers

| | Needs | State |
|---|---|---|
| Windows x64 | Windows 10 or 11 | Tested on Windows 11 |
| Mac with Apple Silicon | macOS 14 or newer | Built and tested automatically on GitHub's Macs. **Nobody has used it on a Mac yet** |
| Mac with Intel | macOS 15 or newer | Built and tested automatically on GitHub's Macs. **Nobody has used it on a Mac yet** |

Docker Desktop is only needed for databases on your own computer. Oracle's images for Intel processors are not reliable on Apple Silicon: [read this first](docs/APPLE_SILICON.md).

## What it does

- **Create an Oracle container** on one page, from an image that is already on the computer, for example `hunsreng/oracle12c:tufu`. Existing databases are never overwritten.
- **Manage Docker**: containers, images, volumes, networks, resource use.
- **Work with Oracle**: connections, explorer, users, tablespaces, SQL workspace, health, character set.
- **Back up and restore** with Data Pump, also for a database on another server, move schemas between databases, schedule backups.
- **Help inside the program**: a guide with search, explanations of Oracle errors, F1 on every page.
- **Look as you like**: Solid, Liquid Glass or Classic, dark or light, English or Khmer. Changing it never interrupts your work.

| Liquid Glass | Classic, light |
|---|---|
| ![Liquid Glass](docs/images/dashboard-glass.png) | ![Classic](docs/images/dashboard-classic.png) |
| ![SQL Workspace](docs/images/sql-glass-light.png) | ![Appearance](docs/images/appearance.png) |

## Install

Files are on [GitHub Releases](https://github.com/srengtheking/tools-db-oracle-docker-window/releases). Compare the download with `SHA256SUMS.txt`.

- Windows: [INSTALLATION](docs/INSTALLATION.md). Upgrading from *Oracle Docker DB Tool*? Your profiles are imported.
- macOS: [INSTALLATION_MACOS](docs/INSTALLATION_MACOS.md)

The Windows files have a self-signed signature and the Mac files an ad-hoc one. Both systems therefore warn about an unknown maker: [what that means](guide/en/signatures.md).

From source, with Python 3.15:

```bash
python -m pip install -r requirements.txt
```
```bash
python main.py
```

## Documentation

The [User Guide](guide/en/welcome.md) is inside the program (**Help and Support**), in English and Khmer. The same texts are the content of the website in `web/`, which is not published yet: [how to publish it](web/README.md).

| For users | For developers |
|---|---|
| [Installation on Windows](docs/INSTALLATION.md), [on macOS](docs/INSTALLATION_MACOS.md) | [Architecture](docs/ARCHITECTURE.md), [Windows and macOS](docs/CROSS_PLATFORM.md) |
| [Create Container](docs/CREATE_CONTAINER.md) | [Interface design](docs/UX_UI_DESIGN.md), [Appearance](docs/THEME_MANAGER.md), [Liquid Glass](docs/LIQUID_GLASS.md) |
| [Docker management](docs/DOCKER_MANAGER.md) | [Testing](docs/TESTING.md), [acceptance checklist](docs/ACCEPTANCE.md) |
| [Oracle connections](docs/ORACLE_CONNECTION.md) | [Build for Windows](docs/BUILD_EXE.md), [installers](docs/BUILD_MSI.md), [for macOS](docs/BUILD_MACOS.md) |
| [Backup and restore](docs/BACKUP_RESTORE.md) | [Signing](docs/CODE_SIGNING.md), [Release](docs/RELEASE_PROCESS.md) |
| [Khmer and Unicode](docs/KHMER_UNICODE.md) | [User Guide](docs/USER_GUIDE.md), [Website](docs/WEBSITE.md) |
| [Apple Silicon](docs/APPLE_SILICON.md) | [Project status](docs/PROJECT_STATUS.md), [Changelog](CHANGELOG.md) |
| [Troubleshooting](docs/TROUBLESHOOTING.md), [Security](docs/SECURITY.md) | [Rules for coding agents](AGENTS.md) |

## Security

Passwords are kept in Windows Credential Manager or the macOS Keychain, and are masked in logs and previews. New containers listen only on your own computer. More: [SECURITY](docs/SECURITY.md).

## Limits

Backups are logical exports: no RMAN and no point-in-time recovery. Schedules and migration need a container on this computer. The full list is in [PROJECT_STATUS](docs/PROJECT_STATUS.md).

## License

Internal Database Management Utility. Free for commercial and development use.
