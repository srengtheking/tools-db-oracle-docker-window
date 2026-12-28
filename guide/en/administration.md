---
title: Users and tablespaces
summary: Create users, give rights, and give the database more space.
category: connect
order: 5
open: users
pages: users,tablespaces
related: explorer,ora-01653,storage-safety
keywords: user schema grant revoke role privilege quota lock unlock password tablespace datafile autoextend resize dba
---
Every change shows its SQL first. It runs only after you confirm it. On a connection marked *Production* you must also type its name.

## Create a user

1. Open **Users and Schemas** and press **New user**.
2. Enter a name and a password, and choose the tablespace and the quota.
3. Select only the rights that the application needs.
4. Read the SQL and confirm.

DBA is never granted automatically. In a container database, create application users in the pluggable database, for example `ORCLPDB1`, not in the root.

## Change a user

| Button | What it does |
|---|---|
| Change password… | Sets a new password |
| Lock, Unlock | Stops or allows logins. The data stays |
| Grant…, Revoke… | Gives or takes one right |
| Quota… | How much space the user may fill in a tablespace |
| Drop user… | Deletes the user **with all tables**. You must type the name |

> [!WARNING] A dropped user cannot be brought back. Make a [backup](backup) of the schema first.

## Tablespaces

A tablespace is the space for tables on the disk of the database. **Tablespaces** shows how full each one is, measured against its maximum size with *autoextend*.

- **Add datafile…** gives more space in a new file.
- **Resize…** changes the size of a file.
- **Autoextend…** lets a file grow by itself up to a limit.

The paths are on the database server, or inside the container, not on your computer. Check the free disk space first: a file that can grow does not help on a full disk.

## See the same with SQL

```sql
SELECT username, account_status, default_tablespace FROM dba_users WHERE oracle_maintained = 'N' ORDER BY username;
SELECT tablespace_name, ROUND(used_percent, 1) AS percent FROM dba_tablespace_usage_metrics ORDER BY 2 DESC;
```
