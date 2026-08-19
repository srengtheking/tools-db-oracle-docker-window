Create a complete Windows desktop application called "Oracle Docker DB Tool" using Python.

GOAL
Build a portable GUI application that can be packaged into a single Windows EXE using PyInstaller. The tool must allow users to configure different Docker Oracle databases on different computers without changing the source code.

TECHNOLOGY
- Python 3
- Tkinter / ttk for GUI
- subprocess for Docker commands
- JSON for configuration
- PyInstaller for EXE
- No external database driver is required because all Oracle operations must run through Docker's sqlplus, expdp and impdp.
- The application must work on Windows 10/11.

MAIN FEATURES

1. CONFIGURATION

Create a Settings page with these fields:

Docker:
- Docker executable/path
- Docker container name
- Docker host/connection if needed

Oracle:
- Oracle service name
- Oracle username
- Oracle password
- Oracle port

Backup/Restore:
- Windows DMP folder
- Docker/container DMP folder

Default values:

Docker container:
oracle12c

Oracle service:
ORCL

Oracle username:
system

Oracle password:
123

Oracle port:
1521

Windows DMP folder:
D:\Oracle12cData\dpdump

Container DMP folder:
/opt/oracle/oradata/dpdump

The user must be able to change every value from the GUI.

Save the configuration to:

config.json

The application must automatically load config.json when it starts.

If config.json does not exist, create it with the default values.

2. MULTIPLE PROFILES

Add support for multiple database profiles.

Example:

- Oracle 12c Local
- Oracle 12c UAT
- Oracle 19c Local
- Oracle 19c UAT

Each profile stores:

- Docker container
- Oracle service
- Oracle username
- Oracle password
- Oracle port
- Windows DMP folder
- Container DMP folder

GUI:

Profile:
[ Oracle 12c Local ▼ ]

[New] [Save] [Delete]

Changing profile should automatically load its configuration.

3. TEST DOCKER

Add a "Test Docker" button.

Execute commands such as:

docker version

and:

docker inspect -f "{{.State.Status}}" <container>

Display the result in the application log.

Show clear success/error messages.

4. TEST ORACLE

Add a "Test Oracle" button.

Execute SQL*Plus inside the Docker container.

Example:

docker exec <container> bash -lc "..."

Use:

sqlplus -s system/password@ORCL

Execute:

SELECT name, open_mode FROM v$database;

Display:

DATABASE NAME
OPEN_MODE

Show clear error messages if Oracle is unavailable.

5. BACKUP DATABASE

Create a "BACKUP DATABASE" button.

The backup must use Oracle Data Pump:

expdp

Before backup:

- Check Docker is running.
- Check the configured container exists and is running.
- Check Oracle connection.
- Create the Oracle DIRECTORY object if necessary.

Example SQL:

CREATE OR REPLACE DIRECTORY DPDUMP AS '/opt/oracle/oradata/dpdump';
GRANT READ, WRITE ON DIRECTORY DPDUMP TO SYSTEM;

Then execute inside Docker:

expdp system/password@ORCL \
DIRECTORY=DPDUMP \
DUMPFILE=ORACLE_BACKUP_YYYYMMDD_HHMMSS.DMP \
LOGFILE=ORACLE_BACKUP_YYYYMMDD_HHMMSS.LOG \
FULL=YES

The generated DMP and LOG files must appear in the configured Windows folder because the Windows folder is bind-mounted to the Docker folder.

Example:

Windows:

D:\Oracle12cData\dpdump

Docker:

/opt/oracle/oradata/dpdump

After backup, show:

Backup completed successfully.

6. RESTORE DATABASE

Create a "RESTORE DATABASE" button.

The user should only need to copy a .DMP file into the configured Windows backup folder.

Example:

D:\Oracle12cData\dpdump\
    VBANX_DB_SHK8-6-26.DMP

When clicking RESTORE:

1. Check Docker.
2. Check container.
3. Check Oracle connection.
4. Check that at least one .DMP file exists.
5. Show a file-selection dialog if multiple DMP files exist.
6. Show the selected DMP filename.
7. Create Oracle DIRECTORY DPDUMP.
8. First validate/read the dump.
9. Ask the user for confirmation.
10. Run impdp.

Example:

impdp system/password@ORCL \
DIRECTORY=DPDUMP \
DUMPFILE=VBANX_DB_SHK8-6-26.DMP \
LOGFILE=RESTORE_YYYYMMDD_HHMMSS.LOG \
FULL=YES

Show the complete output in the GUI.

Do NOT automatically delete the DMP file after restore.

7. RESTORE OPTIONS

Do not hard-code FULL=YES only.

Create a Restore Options dialog with:

Restore mode:

[ Full Database ]
[ Schema ]
[ Tables ]

For Schema restore:

Allow:

SCHEMAS=USERNAME

For table restore:

Allow:

TABLES=SCHEMA.TABLE_NAME

Also provide optional:

REMAP_SCHEMA
REMAP_TABLESPACE
TABLE_EXISTS_ACTION

Example:

TABLE_EXISTS_ACTION=REPLACE

But never use dangerous options automatically without asking the user.

8. DUMP FILE SELECTION

If there are multiple .DMP files:

Show a dialog:

Available backup files:

VBANX_DB_SHK8-6-26.DMP
ORACLE_BACKUP_20260819_153000.DMP
ORACLE_BACKUP_20260818_120000.DMP

Allow the user to select one.

Display:

Filename
Size
Created date

9. LOG VIEWER

Create an Output/Logs tab.

Display:

[15:30:01] Checking Docker...
[15:30:02] Container oracle12c is running.
[15:30:03] Connecting to Oracle...
[15:30:04] Oracle connection successful.
[15:30:05] Starting Data Pump restore...
[15:30:06] Processing object type...
...

Use a scrollable text area.

Add:

[Clear]
[Save Log]
[Open Log Folder]

10. PROGRESS

Show a progress indicator during:

- Docker checking
- Oracle checking
- Backup
- Restore

Do not freeze the GUI.

All Docker/Oracle operations must run in background threads.

11. ERROR HANDLING

Handle:

- Docker is not installed
- Docker is not running
- Container does not exist
- Container is stopped
- Oracle database is not ready
- SQL*Plus connection failure
- expdp failure
- impdp failure
- DMP file not found
- Invalid configuration
- Windows folder does not exist
- Permission errors
- Docker mount path problems

Show user-friendly error messages.

Also write technical errors to the log.

12. SECURITY

Do not expose the Oracle password in normal GUI logs.

When displaying commands, replace password with:

********

Example:

Do NOT show:

sqlplus system/123@ORCL

Show:

sqlplus system/********@ORCL

Store password in config.json for the first version, but structure the application so Windows Credential Manager can be added later.

13. DOCKER PATH VALIDATION

The application must verify that:

Windows folder:

D:\Oracle12cData\dpdump

corresponds to:

Docker folder:

/opt/oracle/oradata/dpdump

Because Docker uses a bind mount.

Provide a "Check Mount" button.

Execute:

docker inspect <container>

and inspect Mounts.

Display:

Windows Path:
D:\Oracle12cData

Container Path:
/opt/oracle/oradata

Status:
OK

If the mount does not exist, display a clear warning.

14. DATABASE STATUS

Add a Dashboard tab.

Display:

Docker:
RUNNING

Container:
oracle12c

Oracle:
OPEN

Service:
ORCL

Port:
1521

DMP Folder:
D:\Oracle12cData\dpdump

Last Backup:
2026-08-19 15:30:00

Last Restore:
2026-08-19 15:40:00

Add:

[Refresh Status]

15. GUI DESIGN

Use a clean professional Windows-style interface.

Tabs:

Dashboard
Backup
Restore
Profiles
Settings
Logs

Use ttk.

Make the window resizable.

Use readable fonts.

Buttons:

Test Docker
Test Oracle
Backup Database
Restore Database
Refresh
Save Configuration
Browse
Open Folder

Use confirmation dialogs before restore.

16. PROJECT STRUCTURE

Create:

OracleDBTool/
│
├── main.py
├── requirements.txt
├── README.md
├── config/
│   └── default_config.json
│
├── app/
│   ├── __init__.py
│   ├── gui.py
│   ├── config_manager.py
│   ├── docker_manager.py
│   ├── oracle_manager.py
│   ├── backup_manager.py
│   ├── restore_manager.py
│   ├── profile_manager.py
│   ├── logger.py
│   └── utils.py
│
├── assets/
│   └── icon.ico
│
└── build/
    └── build.bat

Keep the code modular and maintainable.

17. CONFIGURATION EXAMPLE

Create:

config.json

with:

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
            "container_dump_path": "/opt/oracle/oradata/dpdump"
        }
    }
}

18. BUILD TO EXE

Provide:

requirements.txt

and:

build.bat

Use PyInstaller.

Command:

pyinstaller --onefile --windowed --name OracleDBTool main.py

The final application must be:

dist\OracleDBTool.exe

The EXE must run on another Windows computer without installing Python.

Do NOT hard-code paths.

config.json should be stored beside the EXE or in a suitable application-data directory.

19. PORTABILITY

The application must be usable on different computers.

For example:

Computer A:

Container:
oracle12c

Windows:
D:\Oracle12cData\dpdump

Computer B:

Container:
oracle19c

Windows:
E:\OracleBackup

The user changes the profile/configuration and the same EXE works.

20. IMPORTANT DOCKER COMMAND REQUIREMENT

All Oracle commands must execute inside the configured Docker container.

Use:

docker exec <container> ...

Do not install Oracle Client on Windows.

Do not require Oracle SQL Developer.

The Windows computer only needs Docker Desktop and the Oracle Docker container.

21. CURRENT EXAMPLE

The application must work with this current environment:

Container:
oracle12c

Port:
1521

SID/service:
ORCL

Username:
system

Password:
123

Windows dump folder:

D:\Oracle12cData\dpdump

Docker dump folder:

/opt/oracle/oradata/dpdump

Current backup:

VBANX_DB_SHK8-6-26.DMP

The user should be able to copy:

VBANX_DB_SHK8-6-26.DMP

into:

D:\Oracle12cData\dpdump

open OracleDBTool.exe

select the profile

click RESTORE DATABASE

select the DMP

confirm

and restore it into Oracle.

22. DELIVERABLES

Provide the complete working source code for every file.

Do not provide pseudocode.

Do not omit any required module.

Provide:

1. Complete Python source
2. requirements.txt
3. config example
4. README.md
5. build.bat
6. PyInstaller instructions
7. Explanation of how to configure another computer
8. Explanation of backup
9. Explanation of restore
10. Troubleshooting guide

Before finalizing, review the code for:
- Windows compatibility
- Docker command quoting
- spaces in Windows paths
- password masking
- threading
- subprocess errors
- missing folders
- JSON errors
- multiple profiles
- Oracle Data Pump errors

Make the project production-quality, clean, and easy to extend.