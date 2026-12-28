---
title: Back up a database
summary: Save a schema, tables or the whole database to a dump file.
category: backup
order: 1
open: backup
pages: backup,dumps,jobs
related: restore,scheduler,remote-backup,storage-safety
keywords: expdp export data pump dump dmp full schema table compress
---
The program uses **Oracle Data Pump**, Oracle's own export tool. The result is a *dump file* with a log.

![The Back Up page](backup.jpg)

## Before you start

- The connection has a container with a mapped **dump folder**. In *Connections*, **Detect folder** finds it. For a database on a server, see [Another server](remote-backup).
- There is enough free disk space.

## Make a backup

1. Open **Back Up** and look at the connection shown at the top.
2. Choose what to save:
   - **Schemas**: one or more users with all their objects. The best choice for daily work.
   - **Tables**: written as `HR.EMPLOYEES`.
   - **Full database**: everything. Needs a user with the right to export the whole database.
3. Choose structure and data, or only one of them.
4. Choose a compression. GZIP works with every Oracle edition.
5. Press **Start backup**. Progress and messages appear on the right. You can cancel.

## Was it successful?

The job must say **Completed**. *Completed with warnings* means that a file exists but Oracle reported something: read the log. Compressed files are checked before the original is deleted.

> [!TIP] A backup is only proven when you have restored it. Try it now and then with [another schema name](restore).

## Where the files are

**Open folder** shows the dump folder. **Dump Files** lists all dumps, logs and checksums. Copy important dumps to another disk.

## Limits

- More than one worker (*parallel*) and Oracle's own compression need Enterprise Edition or an extra license.
- The dump file is not encrypted. Keep it in a protected place.
- It is a logical copy. Going back to any moment in time needs RMAN, which this program does not use.
