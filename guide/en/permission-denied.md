---
title: Permission denied
summary: A folder cannot be read or written.
category: trouble
order: 6
open: connections
related: storage-safety,backup
keywords: access is denied mounts denied permission ORA-27040 ORA-39070 file sharing
---
## Meaning

The program, Docker or the Oracle user in the container may not use a folder.

## Possible causes

- Docker Desktop may not share the folder.
- The folder belongs to another user or is protected by the system.
- Inside the container, the user `oracle` has no right to write there.

## Check safely

```bash
docker exec oracle12c ls -ld /opt/oracle/dpdump
```

## Solution

- Use a folder in your own home folder or a folder that you made, not `Program Files`, `Windows` or `/System`.
- In *Docker Desktop > Settings > Resources > File sharing*, add the folder if there is such a list.
- On a Mac, allow Docker to use the folder in *System Settings > Privacy & Security > Files and Folders*.
- For the database itself, use a Docker volume.

Do not run Docker or this program as administrator to get around it, and do not open the folder for everybody.

## In TUFU DB Tools

*Connections > Detect folder* reads the mapping and tests it.
