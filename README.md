# ⚡ Oracle Docker DB Tool

A standalone, portable Windows desktop GUI application for managing Oracle Database operations inside Docker containers.

The application communicates directly with the Docker engine and orchestrates `sqlplus`, Oracle Data Pump Export (`expdp`), and Data Pump Import (`impdp`) commands inside Docker containers. **No Oracle Client, Oracle Instant Client, or SQL Developer installation is required on the host Windows machine.**

---

## 📑 Table of Contents
1. [Key Features](#-key-features)
2. [Technology Stack](#-technology-stack)
3. [Project Architecture](#-project-architecture)
4. [Quick Start (Running from Python)](#-quick-start-running-from-python)
5. [Building Standalone EXE (PyInstaller)](#-building-standalone-exe-pyinstaller)
6. [Configuration & Multiple Profiles](#-configuration--multiple-profiles)
7. [Configuring on Another Computer](#-configuring-on-another-computer)
8. [Database Backup Workflow (expdp)](#-database-backup-workflow-expdp)
9. [Database Restore Workflow (impdp)](#-database-restore-workflow-impdp)
10. [Restore Options Guide](#-restore-options-guide)
11. [Current Example (VBANX_DB_SHK8-6-26.DMP)](#-current-example-vbanx_db_shk8-6-26dmp)
12. [Security & Password Masking](#-security--password-masking)
13. [Troubleshooting & FAQ](#-troubleshooting--faq)

---

## 🌟 Key Features

- 🖥 **Zero Oracle Client Dependencies**: All SQL queries and Data Pump operations run inside the target Docker container via `docker exec`.
- 🗂 **Multi-Profile Management**: Seamlessly configure and switch between multiple Docker Oracle instances (e.g., `Oracle 12c Local`, `Oracle 19c Local`, `Oracle UAT`).
- 🚀 **Asynchronous & Non-Blocking**: All Docker status checks, SQL queries, backups, and restores execute on background worker threads with progress indicators. The GUI never freezes.
- 📦 **One-Click Backup (expdp)**: Automatically configures the Oracle `DIRECTORY DPDUMP` object and generates timestamped `.DMP` and `.LOG` files in your host folder.
- 🔄 **Smart Restore (impdp)**: Scans Windows dump directories, lists available `.DMP` files with file sizes and timestamps, and supports Full, Schema, Table, Remap Schema, and Table Exists Action options with safety confirmation modals.
- 📁 **Docker Bind-Mount Validator**: Inspects Docker container volume mounts and confirms synchronization between your Windows folder and the container's dump path.
- 🔒 **Enterprise-Grade Password Redaction**: Automatic regex password masking (`********`) ensures credentials are never displayed in GUI logs, command previews, or written log files.
- 📦 **Single EXE Distribution**: Easily compiled into a standalone `dist\OracleDBTool.exe` using PyInstaller.

---

## 🛠 Technology Stack

- **Platform**: Windows 10 / Windows 11 (64-bit)
- **Language**: Python 3.8+ (Pure Python standard library GUI)
- **GUI Framework**: Tkinter / `ttk` with high-DPI awareness
- **Subprocess Execution**: Python `subprocess` with real-time stream parsing and Windows console suppression
- **Config Storage**: JSON (`config.json`)
- **Packager**: PyInstaller (`--onefile --windowed`)

---

## 🏗 Project Architecture

```
OracleDBTool/
│
├── main.py                     # Application entry point, DPI awareness, error handlers
├── requirements.txt            # Python dependencies (pyinstaller)
├── README.md                   # Full user guide & troubleshooting
├── config.json                 # Active user configuration and profiles
├── build.bat                   # Quick root build script
│
├── config/
│   └── default_config.json     # Default template shipped with app
│
├── app/
│   ├── __init__.py             # App package definition
│   ├── gui.py                  # Tkinter/ttk 6-tab interface & modal dialogs
│   ├── config_manager.py       # Configuration loading, validation, saving
│   ├── profile_manager.py      # Profile switching, cloning, CRUD logic
│   ├── docker_manager.py       # Docker CLI execution, inspect, mount verification
│   ├── oracle_manager.py       # SQL*Plus runner, database status check, DIRECTORY management
│   ├── backup_manager.py       # Data Pump expdp runner, progress monitoring
│   ├── restore_manager.py      # Data Pump impdp runner, dump discovery, options
│   ├── logger.py               # Thread-safe logging, password masking, log persistence
│   └── utils.py                # Formatting, path helpers, security filters
│
├── assets/
│   ├── icon.ico                # Application icon
│   └── generate_icon.py        # Icon generator utility
│
├── build/
│   ├── build.bat               # PyInstaller build batch file
│   └── OracleDBTool.spec       # PyInstaller specification
│
└── tests/
    └── test_core.py            # Automated unit test suite
```

---

## 🚀 Quick Start (Running from Python)

1. Ensure Python 3.8+ is installed on your Windows machine.
2. Open PowerShell or Command Prompt in the project folder:
   ```cmd
   cd D:\tools\tools-db
   ```
3. Run the unit tests to verify system compatibility:
   ```cmd
   python -m unittest discover -s tests
   ```
4. Start the application:
   ```cmd
   python main.py
   ```

---

## 📦 Building Standalone EXE (PyInstaller)

To create a single standalone `OracleDBTool.exe` that runs on any Windows machine without requiring Python:

### Method 1: Using the automated build script (Recommended)
Double-click `build.bat` in the root folder, or run:
```cmd
build.bat
```

### Method 2: Manual PyInstaller command
1. Install PyInstaller:
   ```cmd
   pip install -r requirements.txt
   ```
2. Build the executable:
   ```cmd
   pyinstaller --onefile --windowed --name OracleDBTool --icon=assets\icon.ico --add-data "config\default_config.json;config" --add-data "assets\icon.ico;assets" main.py
   ```
3. The executable will be generated at:
   ```
   dist\OracleDBTool.exe
   ```

You can distribute `dist\OracleDBTool.exe` along with `config.json` to any Windows computer.

---

## ⚙ Configuration & Multiple Profiles

Configuration is stored in `config.json` located alongside the executable.

### Example `config.json`:
```json
{
    "active_profile": "Oracle 12c Local",
    "profiles": {
        "Oracle 12c Local": {
            "container": "oracle12c",
            "service": "ORCL",
            "username": "system",
            "password": "123",
            "port": 1521,
            "windows_dump_path": "D:\\Oracle12cData\\dpdump",
            "container_dump_path": "/opt/oracle/oradata/dpdump",
            "docker_path": "docker",
            "last_backup": "",
            "last_restore": ""
        },
        "Oracle 19c Local": {
            "container": "oracle19c",
            "service": "ORCLCDB",
            "username": "system",
            "password": "123",
            "port": 1521,
            "windows_dump_path": "D:\\Oracle19cData\\dpdump",
            "container_dump_path": "/opt/oracle/oradata/dpdump",
            "docker_path": "docker",
            "last_backup": "",
            "last_restore": ""
        }
    }
}
```

### Profile Fields:
- **Docker Container**: Name of the Docker container running Oracle (e.g. `oracle12c`).
- **Oracle Service/SID**: Oracle database service name or SID (e.g. `ORCL` or `ORCLCDB`).
- **Oracle Username**: Database user (typically `system` or `sys`).
- **Oracle Password**: Database user password.
- **Oracle Port**: Listener port mapped to host (default `1521`).
- **Windows Dump Folder**: Directory on Windows where `.DMP` files are located (e.g. `D:\Oracle12cData\dpdump`).
- **Container Dump Folder**: Mount path inside the Docker container (e.g. `/opt/oracle/oradata/dpdump`).
- **Docker Executable**: Command or full path for Docker CLI (default `docker`).

---

## 💻 Configuring on Another Computer

When deploying `OracleDBTool.exe` to a new computer:

1. **Prerequisites on Target Computer**:
   - Install **Docker Desktop for Windows**.
   - Start your Oracle container with a bind mount for dump files.
     Example docker run command:
     ```cmd
     docker run -d -p 1521:1521 -v D:\OracleData\dpdump:/opt/oracle/oradata/dpdump --name oracle_test container-registry.oracle.com/database/enterprise:12.2.0.1-slim
     ```
   Any Windows folder and any container path work; the tool reads the mapping from the container.
2. **Copy `OracleDBTool.exe`** to any directory on the new machine (e.g., `C:\Tools\OracleDBTool.exe`).
3. Launch `OracleDBTool.exe`.
4. In the **Profiles** tab, set **Docker Container**, **Service**, **Username** and **Password**, then save.
   - **Windows Dump Folder** and **Container Dump Folder** can stay empty. On startup (and before every
     backup/restore) the tool finds the folder mapped into the container, fills both fields in, checks that
     a file written on Windows is visible and writable inside the container, and points the Oracle
     `DPDUMP` directory at it.
   - Click **🔎 Auto-detect** to fill them in by hand. If the container has several Windows folders mapped,
     enter the Windows folder to use and click Auto-detect.
   - A profile copied from another computer with paths that don't exist here is corrected the same way.
5. Click **Test Oracle**. If the service name is wrong, the error lists the services the container offers.
6. Click **Check Mount** to see the detected mapping.

---

## 💾 Database Backup Workflow (expdp)

1. Open **Oracle Docker DB Tool**.
2. Select your active profile from the top-right dropdown.
3. Switch to the **Backup Database** tab.
4. Select the desired **Backup Mode**:
   - **Full Database (`FULL=YES`)**: Exports the entire database.
   - **Specific Schema(s)**: Exports selected schemas (e.g. `HR,SCOTT`).
   - **Specific Table(s)**: Exports selected tables (e.g. `HR.EMPLOYEES,HR.DEPARTMENTS`).
5. Click **🚀 START DATABASE BACKUP**.
6. The tool automatically:
   - Verifies Docker and Container availability.
   - Tests Oracle connectivity.
   - Automatically executes:
     ```sql
     CREATE OR REPLACE DIRECTORY DPDUMP AS '<container_dump_path>';
     GRANT READ, WRITE ON DIRECTORY DPDUMP TO <user>;
     ```
   - Executes `expdp` inside the container:
     ```cmd
     expdp system/********@ORCL DIRECTORY=DPDUMP DUMPFILE=ORACLE_BACKUP_YYYYMMDD_HHMMSS.DMP LOGFILE=ORACLE_BACKUP_YYYYMMDD_HHMMSS.LOG FULL=YES
     ```
7. Output streams in real-time. Upon completion, the new `.DMP` file appears immediately in your Windows dump folder and in the **Existing Backups** list.

---

## 🔄 Database Restore Workflow (impdp)

1. Copy your `.DMP` backup file into your configured Windows dump directory (e.g. `D:\Oracle12cData\dpdump`).
2. Open **Oracle Docker DB Tool** and select your active profile.
3. Switch to the **Restore Database** tab.
4. Click **🔄 Refresh DMP List** if your file was just copied.
5. Click on the `.DMP` file in the list.
6. Choose your **Restore Mode** and customize options (e.g., `REMAP_SCHEMA`, `TABLE_EXISTS_ACTION`).
7. Click **⚡ RESTORE DATABASE**.
8. A confirmation dialog will appear displaying the target container, service, DMP file, and options. Confirm the prompt.
9. The tool runs `impdp` inside the container with live logging.
10. Review the log output in the **Logs & Output** tab.

---

## ⚙ Restore Options Guide

The tool supports the full range of Oracle Data Pump Import options:

| Option | Description | Example |
| :--- | :--- | :--- |
| **Full Database** | Imports entire dump file content (`FULL=YES`) | `FULL=YES` |
| **Schema(s)** | Imports specific schema objects | `SCHEMAS=HR,SALES` |
| **Table(s)** | Imports specific tables | `TABLES=HR.EMPLOYEES` |
| **REMAP_SCHEMA** | Restores objects into a different schema name | `PROD_USER:DEV_USER` |
| **REMAP_TABLESPACE** | Remaps objects from one tablespace to another | `TBS_PROD:TBS_DEV` |
| **TABLE_EXISTS_ACTION** | Action when table already exists | `REPLACE`, `APPEND`, `TRUNCATE`, `SKIP` |
| **Disable Constraints** | Disables constraints during load | `TRANSFORM=DISABLE_CONSTRAINTS:Y` |
| **Skip Statistics** | Excludes optimizer statistics for faster import | `EXCLUDE=STATISTICS` |

---

## 📌 Current Example (`VBANX_DB_SHK8-6-26.DMP`)

To restore the sample backup `VBANX_DB_SHK8-6-26.DMP`:

1. Copy `VBANX_DB_SHK8-6-26.DMP` into:
   ```
   D:\Oracle12cData\dpdump\VBANX_DB_SHK8-6-26.DMP
   ```
2. Launch `OracleDBTool.exe`.
3. Ensure profile **Oracle 12c Local** is selected:
   - Container: `oracle12c`
   - Service: `ORCL`
   - Windows Dump: `D:\Oracle12cData\dpdump`
   - Container Dump: `/opt/oracle/oradata/dpdump`
4. Navigate to the **Restore Database** tab.
5. Select `VBANX_DB_SHK8-6-26.DMP` from the list.
6. Click **⚡ RESTORE DATABASE**.
7. Confirm the restoration prompt.
8. The database is restored directly into the Oracle container.

---

## 🔒 Security & Password Masking

The application implements rigorous security filters across all layers:
- All database passwords in SQL*Plus connection strings, Data Pump commands, and shell invocations are masked with `********` before display or file logging.
- Passwords are never logged in plaintext.
- The UI features a toggleable password mask for the Settings form.

---

## ❓ Troubleshooting & FAQ

### 1. Docker is reported as STOPPED or Not Found
- **Cause**: Docker Desktop is not running or `docker` is not in the system `PATH`.
- **Solution**: Open Docker Desktop and wait until the status indicates "Engine Running". If installed in a non-standard path, specify the full path in **Settings** -> **Docker Executable** (e.g. `C:\Program Files\Docker\Docker\resources\bin\docker.exe`).

### 2. Container status shows "NOT_FOUND" or "EXITED"
- **Cause**: The container name in your profile does not match Docker.
- **Solution**: Run `docker ps -a` in PowerShell to see all container names. Enter the exact container name into the **Docker Container** field in Settings and click Save.

### 3. Oracle Connection Failed (`ORA-01017: invalid username/password`)
- **Cause**: Incorrect database username or password.
- **Solution**: Update the username and password in **Settings** and click **Test Connection**.

### 4. Oracle Connection Failed (`ORA-12154` or `ORA-12541`)
- **Cause**: Oracle listener is not yet ready or service name is incorrect.
- **Solution**: Ensure the database initialization has completed inside Docker. Verify the SID/Service name (e.g. `ORCL` or `ORCLCDB` or `XEPDB1`).

### 5. Data Pump Error: `ORA-39002: invalid operation` / `ORA-39070: Unable to open the log file`
- **Cause**: Oracle DIRECTORY object cannot write to the container dump folder, or the mount is missing.
- **Solution**: Click **Check Mount Mapping** in the Dashboard. Ensure the host folder `D:\Oracle12cData\dpdump` is properly mounted to `/opt/oracle/oradata/dpdump` in your Docker container configuration.

### 6. Spaces in Windows Paths
- The application automatically quotes and normalizes Windows paths (e.g., `C:\Program Files\Oracle Data\dpdump`).

---

## 📄 License
Internal Database Management Utility. Free for commercial and development use.
