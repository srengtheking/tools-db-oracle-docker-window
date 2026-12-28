---
title: Connect without Docker
summary: Work with a database on a server, with no Docker on your computer.
category: start
order: 7
open: connections
related: connections,remote-backup,tls
keywords: remote server no docker
---
Docker is only needed for databases on your own computer. For a database on a server:

1. Open **Connections** and press **New connection**.
2. Enter the host, the port and the service name. Ask the database administrator if you do not know them.
3. Leave the container in *Docker container and dump folder* empty.
4. Enter the user and the password, press **Test connection**, then **Save**.
5. Press **Use this connection**.

## What works

| Works | Does not work |
|---|---|
| Explorer, SQL Workspace, users, tablespaces, health, monitoring | Docker pages |
| [Back up and restore](remote-backup) through the connection | Schedules |
| Khmer and Unicode checks | Schema Migration |

The Docker pages then say that Docker was not found. That is fine.
