---
title: Create your first Oracle container
summary: From an image to a tested database, step by step.
category: container
order: 1
open: create
pages: create
related: import-image,storage-safety,advanced-container,container-startup
keywords: create container quick create oracle database new password port volume
---
You need Docker Desktop and an Oracle image on this computer. To load an image, see [Get an Oracle image](import-image).

![Quick Create](create.jpg)

## Fill in the form

1. Open **Create Container**.
2. **Oracle image**: choose the image. The program reads its start scripts to learn which settings it understands. Nothing is downloaded.
3. **Container name**: for example `oracle12c`.
4. **Password**: for SYS and SYSTEM. Use 8 to 30 letters, digits, `_`, `#` or `-`, starting with a letter, with a capital letter, a small letter and a digit. *Generate a strong password* makes one. Save it in a safe place.
5. **Database port**: a free port is suggested. Inside the container Oracle always uses 1521.
6. **Docker volume for the database**: keep the suggestion. The volume holds the database and survives removing the container.
7. **Folder for dump files**: a folder on your computer for backups. Without it, backup and restore do not work.

Example:

| Field | Value |
|---|---|
| Image | `hunsreng/oracle12c:tufu` |
| Container name | `oracle12c` |
| Port on this computer | `1535` |
| Port in the container | `1521` |

::: windows
A good folder for dump files is `C:\OracleData\oracle12c\dpdump`.
:::

::: macos
A good folder for dump files is `/Users/yourname/OracleData/oracle12c/dpdump`. Folders in your home folder are already shared with Docker Desktop.
:::

## Create and wait

1. Press **Review and create**. The program checks the image, name, port, storage, memory and password. Correct everything marked as *fail*.
2. Press **Create**. Docker may ask whether it may share the folder: answer **Yes**.
3. Wait. Oracle creates its files on the first start. On our test computer Oracle 12.2 needed about 5 minutes; it can take much longer.

The page says **ready** only after a real login worked. If it stops earlier, it shows which stage is missing. **Continue waiting and test again** checks the same container again and creates nothing new.

## After that

- Press **Open SQL Workspace** and try `SELECT 'Hello TUFU DB Tools' FROM dual;`
- Press **Create a backup**. See [Back up](backup).

If it does not work, read [The Oracle container does not start](container-startup).
