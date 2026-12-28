# Backup and restore

Oracle Data Pump runs inside the container. The container needs a mapped Windows folder; the application finds it.

## Backup

Full, schemas or tables; structure and/or data; GZIP, ZIP or Oracle compression. The archive is checked before the original dump is deleted. *Consistent* uses `FLASHBACK_TIME`. More than one worker needs Enterprise Edition (ORA-39094 on Standard Edition).

## Restore

1. Select the file and press *Read contents* to see its schemas.
2. Choose what to restore, new names if needed, and what happens to existing tables. **Skip is the default.**
3. *Replace*, *Truncate* and *Drop schema* delete data. Dropping needs the schema name typed.

A schema that does not exist is created first. **Changed from version 1**: it gets the password you enter (or a random one) and no DBA role unless you choose it. Version 1 used the password `123` and DBA.

If a drop does not fully work, the import does not start. `ORA-31684: Object type USER already exists` is normal.

## Migration

Copies schemas between two databases on this computer, then compares objects and the row count of every table. The source is only read. Tables that already exist in the target are skipped, never overwritten, and reported as a difference.

## Scheduler

Uses Windows Task Scheduler. The computer must be on, you must be signed in, and Docker and the container must be running. Cleanup keeps the newest *N* backups **of that schedule**, runs only after a successful backup, and never touches other files.

## Restore to a database on another server

Works for every connection **without a container**. Nothing has to be installed or shared on the server: the dump is sent through the Oracle connection.

1. In *Connections*, add the server (host, port, service) and leave **Container** empty. Make it the active connection.
2. Open *Restore* and select a dump, or press **Add dump file** to pick one anywhere on this computer. `.dmp`, `.gz` and `.zip` work.
3. Choose the **Folder on the server** (an Oracle DIRECTORY). For a very large dump, copy the file there yourself and enter its name in **File already there**.
4. Press **Start restore**. The application uploads the dump, reads which schemas it contains, creates missing users, imports, and removes its temporary files.

The user needs the role `DATAPUMP_IMP_FULL_DATABASE` (or imports only into its own schema) and access to the folder:

```sql
GRANT READ, WRITE ON DIRECTORY DATA_PUMP_DIR TO your_user;
```

## Back up a database on another server

*Back Up* works for these connections too. Data Pump writes the dump into the **Folder on the server**; the application copies it to a folder on this computer, checks it by reading it again, writes its SHA-256 to the job log, and removes it from the server. The server needs free space for the dump during that time. The user needs `DATAPUMP_EXP_FULL_DATABASE`, or backs up only its own schema. Not available: several workers, split files, ZIP, schedules.

## Network

- **A dump holds your data in readable form.** Without an encrypted connection the application asks before it sends one. Turn on *Encrypted connection (TLS)* in Connections if the server offers TCPS, or use a VPN.
- If the network fails during a copy, the application connects again for about two minutes and goes on where it stopped. If it fails while Oracle imports or exports, the job stops with an error.
- Size and, for backups, SHA-256 of the saved file are checked. The content of an uploaded dump is checked by Data Pump, not by a checksum.

## A backup you have not restored is not proven

Restore it to another schema or container from time to time. A Data Pump export is a logical copy; it does not replace RMAN for point-in-time recovery.
