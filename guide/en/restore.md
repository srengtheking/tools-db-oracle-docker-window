---
title: Restore a dump file
summary: Load a dump, rename schemas, and avoid losing data.
category: backup
order: 2
open: restore
pages: restore
related: backup,ora-39171,ora-01653,khmer-unicode
keywords: impdp import remap schema tablespace replace truncate skip
---
![The Restore page](restore.jpg)

> [!WARNING] Restoring writes to the active connection. Look at its name at the top of the window before you start.

## Restore step by step

1. Open **Restore** and select the dump file, or press **Add dump file**. `.dmp`, `.gz` and `.zip` work.
2. Press **Read contents**. It lists the schemas in the dump and changes nothing.
3. Choose what to restore: everything, schemas or tables.
4. Enter new names if you want a copy next to the original.
5. Choose what happens to **tables that already exist**.
6. Press **Start restore** and read the summary before you confirm.

## Tables that already exist

| Choice | Result |
|---|---|
| **Skip** (default) | Existing tables stay as they are |
| Append | Rows are added |
| Truncate | All rows are deleted first |
| Replace | The table is dropped and created again |

*Truncate*, *Replace* and *Drop schema first* delete data. The program asks again, and dropping a schema needs its name typed.

## Restore under another name

Enter `HR:HR_TEST` to load the schema HR as HR_TEST. This is the safest way to test a backup. *Remap tablespace* does the same for tablespaces that do not exist in the target.

A new user gets the password that you enter, or a random one. It does not get the DBA role.

## After the restore

- *Completed with warnings* is common. `ORA-31684: Object type USER already exists` is harmless.
- **Explain errors** in *Job History* looks up the messages.
- Count a few tables in the [SQL Workspace](sql-workspace) to be sure.
