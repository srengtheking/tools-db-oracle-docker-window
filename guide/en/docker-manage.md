---
title: Manage containers
summary: Start, stop, logs, limits, networks and monitoring.
category: container
order: 5
open: containers
pages: containers,networks,dockermon
related: first-container,container-startup,storage-safety
keywords: start stop restart logs terminal sqlplus limits rename network monitor stats
---
![The Containers page](containers.jpg)

Select a container. The buttons above the table and the right mouse button show what you can do.

| Action | What happens |
|---|---|
| Start, Stop, Restart | Oracle gets 120 seconds to shut down cleanly |
| Logs | The container's own messages; *Explain errors* looks them up |
| Test Oracle | A real login test |
| SQL*Plus, Terminal | Opens a terminal window in the container |
| Limits | Changes memory and processors without creating it again |
| Ports and folders | Shows how to create a copy with other mappings; Docker cannot change them later |
| Save as connection | Adds it to *Connections* |
| Remove | Removes a stopped container. Volumes and folders stay |

## Networks

Containers on the same Docker network can reach each other by name. Most people do not need this.

## Monitoring

**Docker Monitor** shows processor and memory use while the page is open. It uses no resources when it is closed.
