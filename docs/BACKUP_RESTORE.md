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

## A backup you have not restored is not proven

Restore it to another schema or container from time to time. A Data Pump export is a logical copy; it does not replace RMAN for point-in-time recovery.
