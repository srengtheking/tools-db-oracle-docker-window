---
title: Back up and restore another server
summary: Through the Oracle connection, without access to the server's disk.
category: backup
order: 3
open: backup
related: backup,restore,tls,without-docker
keywords: remote server directory datapump DATA_PUMP_DIR upload download resume
---
This works for connections **without a container**. Nothing has to be installed on the server.

## Three different places

| Name | Example | Where it is |
|---|---|---|
| Local folder | `C:\Backups` or `/Users/yourname/Backups` | Your computer |
| Container path | `/opt/oracle/dpdump` | Inside a Docker container |
| Oracle DIRECTORY | `DATA_PUMP_DIR` | A folder on the database server, known to Oracle by this name |

Data Pump always writes to a DIRECTORY on the server. The program copies the file from or to there through the connection.

## Rights you need

```sql
GRANT READ, WRITE ON DIRECTORY DATA_PUMP_DIR TO your_user;
```

To back up more than your own schema you also need the role `DATAPUMP_EXP_FULL_DATABASE`, for restoring `DATAPUMP_IMP_FULL_DATABASE`. Ask the administrator.

## Back up

1. Make the server the active connection and open **Back Up**.
2. Choose the **Folder on the server** and the folder on this computer.
3. Press **Start backup**. The dump is made on the server, copied, checked by reading it again, and removed from the server. Its SHA-256 is in the job log.

## Restore

1. Open **Restore**, select the dump and choose the **Folder on the server**.
2. Press **Start restore**. The file is uploaded, imported and removed.

For very large dumps, copy the file to the server yourself and enter its name in **File already there**.

## If the network fails

A copy goes on where it stopped, for up to about two minutes of failure. If the connection breaks while Oracle imports or exports, the job stops with an error.

> [!WARNING] A dump contains your data in readable form. Without an encrypted connection the program asks before it sends one. Use [TLS](tls) or a VPN.

## Limits

No parallel workers, split files, ZIP, schedules, or dropping schemas on servers. Tested with a dump of 23 MB; not yet with dumps of many gigabytes.
