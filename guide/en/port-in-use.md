---
title: The port is already in use
summary: Another program or container has the port.
category: trouble
order: 5
open: create
related: first-container,docker-manage
keywords: port is already allocated address already in use bind 1521
---
## Meaning

Only one program can listen on a port. The database port that you chose is taken.

## Possible causes

- Another container uses it, also after a restart of Docker.
- Oracle is installed directly on this computer and uses 1521.
- The system has reserved the port.

## Check safely

::: windows
```powershell
Get-NetTCPConnection -LocalPort 1521 -State Listen | Select-Object LocalAddress, OwningProcess
```
:::

::: macos
```bash
lsof -nP -iTCP:1521 -sTCP:LISTEN
```
:::

```bash
docker ps --format "{{.Names}}  {{.Ports}}"
```

## Solution

Choose another port on your computer, for example `1535`. The port inside the container stays 1521. Use the new port in the connection too. Do not stop a program that you do not know.

## In TUFU DB Tools

*Create Container* finds used ports and suggests a free one.
