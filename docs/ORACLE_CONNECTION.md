# Oracle connections

- Uses python-oracledb in thin mode: no Oracle Client for 12.1 and later. For older databases or encrypted network connections set the *Oracle Client folder* in Settings and restart.
- Connect by service name (recommended, needed for a PDB) or SID.
- **Read-only protection** blocks changes from this application. SELECT runs in a read-only transaction. It is a safety net, not a replacement for a restricted database user.
- **Environment = Production** adds a red border and stronger confirmations.
- **Refused passwords are not repeated.** After ORA-01017 the same password is not sent again until you change it or press *Test connection*. A page that refreshes itself can therefore not lock the account.
- Connections without a Docker container can be browsed, monitored and queried. Dump files can be restored to them (see [Backup and restore](BACKUP_RESTORE.md)). Backup, schedules and migration need a container on this computer.
- A connection marked **read-only** refuses every change made by this application, not only in the SQL workspace.

## SQL Workspace

One session for each tab, auto-commit is off. Ctrl+Enter runs the statement at the cursor, F5 the script. Statements that delete or change everything ask first. SQL*Plus commands such as `SPOOL` are not supported.
