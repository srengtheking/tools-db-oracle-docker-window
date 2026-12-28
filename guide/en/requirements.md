---
title: System requirements
summary: What your computer needs, with and without Docker.
category: start
order: 2
open: engine
pages: engine
related: install-windows,install-macos,apple-silicon
keywords: memory ram cpu disk windows mac version
---
## Computer

| | Windows | Mac |
|---|---|---|
| System | Windows 10 or 11, 64-bit | macOS 14 or newer (Apple Silicon), macOS 15 or newer (Intel) |
| Memory | 8 GB; 16 GB is better with a local database | 8 GB; 16 GB is better with a local database |
| Free disk | 300 MB for the program | 300 MB for the program |

## For a local Oracle database

- Docker Desktop.
- An Oracle image, for example one that you or your team built. The program can load it from a TAR file or pull it from a registry.
- About 10 GB of free disk space for the image and at least 6 GB for a new database.
- At least 2 GB of free memory for each database that runs.

On a computer with 8 GB, run one database at a time and choose *Settings > Performance mode > Low Resource*.

> [!WARNING] Oracle 12c and 19c images are normally made for Intel and AMD processors. On a Mac with Apple Silicon they may not work. Read [Oracle on Apple Silicon](apple-silicon) first.

## For a database on another computer

Only the network connection. Docker and an Oracle Client are not needed for Oracle 12.1 and newer.

## Licenses

TUFU DB Tools costs nothing. Oracle Database and Docker Desktop have license terms of their own, and larger companies may need to pay for Docker Desktop. Check them before you use either at work.
