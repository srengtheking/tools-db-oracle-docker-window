---
title: The Oracle container does not start
summary: It stops during creation, or never becomes ready.
category: trouble
order: 8
open: containers
related: first-container,disk-space,image-architecture,lrm-00109
keywords: exited 137 oom database setup was not successful starting unhealthy init failed
---
## Meaning

The container stopped, or Oracle inside it is not open. The container is kept so that you can read its log.

## Possible causes

- The first start is not finished. It can take 5 to 30 minutes.
- Too little memory. Exit code **137** often means that the system stopped it.
- The disk is full.
- Database files are in a folder on the computer instead of a volume.
- The image is [for another processor](image-architecture).

## Check safely

```bash
docker logs --tail 200 oracle12c
docker inspect --format "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}" oracle12c
```

Look for the first line with `ORA-`, `DBT-` or `FATAL`.

## Solution

- If the log still changes, wait. Then press **Continue waiting and test again**.
- For exit code 137, give Docker more memory or close other programs.
- After a failed creation, choose a **new** volume name and create the container again. Do not reuse the unfinished one.
- If the database worked before, do not create anything new. Check that the same volume and SID are used.

## In TUFU DB Tools

*Containers > Logs > Explain errors*.
