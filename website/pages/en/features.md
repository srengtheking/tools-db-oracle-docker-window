# Features

![SQL Workspace](sql.jpg)

## Oracle in Docker

- Create an Oracle container on one page, or with full control over ports, storage, memory, networks and variables.
- The program reads what your image supports. Images that you already have are not downloaded again.
- Every risk is checked first: ports, names, disk space, memory, folders that overlap, and databases that already exist.
- *Ready* means that a real login worked.
- Start, stop, logs, limits, volumes, networks and monitoring for all containers.

[Create your first Oracle container](first-container)

## Databases and SQL

- Databases on your computer and on servers, with encrypted connections. No Oracle Client for Oracle 12.1 and newer.
- Explorer, users, tablespaces, health check and session monitor.
- An SQL editor with tabs. Each has its own session; nothing is committed by itself.
- Results as CSV or Excel, with correct Khmer.

[SQL Workspace](sql-workspace)

## Backup and restore

- Full, schema or table backups with Oracle Data Pump.
- Restore under another schema name. Existing tables are skipped unless you decide otherwise.
- Backup and restore on a server, only through the database connection.
- Daily, weekly or monthly backups with Windows Task Scheduler or launchd on macOS.
- Copy schemas between two databases, with a comparison of every row count.

[Back up a database](backup)

## Khmer and Unicode

- Shows the character sets of the database and tests Khmer text there and back.
- The program is available in English and Khmer.

[Khmer and Unicode](khmer-unicode)

## Made for daily work

- Three styles, each dark and light: Solid, Liquid Glass and Classic.
- Works on computers with 8 GB of memory.
- A guide inside the program. Press F1.

![The User Guide in the program](guide.jpg)

![Appearance](appearance.jpg)

## What it cannot do

- Backups are logical exports. For point-in-time recovery you need RMAN.
- Oracle images for Intel processors are not reliable on Apple Silicon. [Read more](apple-silicon)
- Moving from Oracle 12c to 19c uses the same steps as other migrations, but has not been tested yet.
