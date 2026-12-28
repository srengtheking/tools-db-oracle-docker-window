---
title: Docker is not running
summary: The engine does not answer, or the docker command was not found.
category: trouble
order: 2
open: engine
related: install-docker,without-docker
keywords: docker engine daemon not running docker desktop wsl pipe
---
## Meaning

The program cannot reach the Docker engine. Databases in containers are not available. Databases on servers still work.

## Possible causes

- Docker Desktop is not started or is still starting.
- Docker Desktop is not installed.
- The `docker` command is in an unusual folder.
- On Windows, WSL 2 has a problem.

## Check safely

```bash
docker version
```

If only the *Client* part appears, the engine is not running.

::: windows
```powershell
wsl --status
```
:::

## Solution

1. Start Docker Desktop, or press **Open Docker Desktop** in *Docker Status*.
2. Wait until it says that the engine is running, then press **Refresh**.
3. If the command was not found, enter its path in *Settings > Docker command*.
4. If it still does not start, restart the computer and read the message of Docker Desktop.

## In TUFU DB Tools

*Docker Status* shows what was found.
