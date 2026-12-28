---
title: Not enough disk space
summary: The disk, Docker's own disk, or the dump folder is full.
category: trouble
order: 7
open: engine
related: storage-safety,ora-01653,ora-00257
keywords: no space left on device disk full ORA-27072 docker system df
---
## Meaning

Oracle or Docker cannot write any more. A database can stop because of this.

## Possible causes

- The disk of your computer is full.
- Docker's virtual disk has reached its limit.
- Old dumps, images and logs fill the disk.

## Check safely

```bash
docker system df
docker exec oracle12c df -h /opt/oracle
```

## Solution

1. Move old dump files to another disk. *Dump Files* shows their size.
2. Remove images that you no longer need in **Images**. Docker refuses if one is in use.
3. If Docker's disk is too small, raise its limit in *Docker Desktop > Settings > Resources*.

> [!WARNING] Do not use `docker system prune --volumes` or `docker volume prune`. They can delete a database whose container is stopped or removed. Never delete `.dbf`, `.ctl` or redo log files.

## In TUFU DB Tools

The dashboard shows the free space. *Create Container* checks it first.
