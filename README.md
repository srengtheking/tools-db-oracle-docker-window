# TUFU DB Tools

**Oracle Management Studio** by TUFU-DEV. A Windows desktop application to create, manage, back up and restore Oracle databases that run in Docker. For Oracle 12c and 19c on Windows 10 and 11.

One EXE file. No Oracle Client, no Python, no cloud, no paid service.

![Dashboard](docs/images/dashboard.png)

> Version 2.0.0-beta.1. See [what is tested and what is not](docs/PROJECT_STATUS.md) before using it on important data.

## What it does

- **Create an Oracle container** with a wizard, from an image that is already on the computer, for example `hunsreng/oracle12c:tufu`. Existing databases are never overwritten.
- **Manage Docker**: containers, images, volumes, networks, resource use.
- **Work with Oracle**: connections, explorer, users, tablespaces, SQL workspace, health, character set.
- **Back up and restore** with Data Pump, restore to a database on another server, move schemas between databases, schedule backups.
- **Monitor and diagnose**: sessions, storage, archive logs, performance, explanations of Oracle errors.

![Create Container](docs/images/create-container.png)

## Start

1. Start Docker Desktop.
2. Start `TUFU-DB-Tools.exe`.
3. New database: **Create Container**. Existing database: **Oracle Database > Connections > New connection**.

Upgrading from *Oracle Docker DB Tool*? Your profiles are imported. See [INSTALLATION](docs/INSTALLATION.md).

From source:

```powershell
pip install -r requirements.txt
```
```powershell
python main.py
```

## Documentation

| For users | For developers |
|---|---|
| [Installation and upgrade](docs/INSTALLATION.md) | [Architecture](docs/ARCHITECTURE.md) |
| [Create Container](docs/CREATE_CONTAINER.md) | [Interface design](docs/UX_UI_DESIGN.md) |
| [Docker management](docs/DOCKER_MANAGER.md) | [Testing](docs/TESTING.md) |
| [Oracle connections](docs/ORACLE_CONNECTION.md) | [Building the EXE](docs/BUILD_EXE.md) |
| [Backup and restore](docs/BACKUP_RESTORE.md) | [Project status](docs/PROJECT_STATUS.md) |
| [Khmer and Unicode](docs/KHMER_UNICODE.md) | [Rules for coding agents](AGENTS.md) |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | [Changelog](CHANGELOG.md) |
| [Security](docs/SECURITY.md) | |

## License

Internal Database Management Utility. Free for commercial and development use.
