---
title: Where the database is stored
summary: Volumes, folders, and how not to lose data.
category: container
order: 4
open: volumes
pages: volumes
related: first-container,disk-space,backup
keywords: volume folder mapping bind mount data loss reuse symlink
---
| Storage | Good for | Risk |
|---|---|---|
| Docker volume | The database | Lost only if you remove the volume |
| Folder on your computer | Dump files | Slow or not usable for database files |
| Inside the container | Nothing | Removing the container deletes the database |

## What the program refuses

- a new database in storage that is not empty
- the same database files in two containers, also when one is stopped, and also through a link or junction
- a dump folder inside the database folder, or the other way round
- a whole drive or the root folder as database folder

## Use an old database again

1. Open *Create Container > Advanced options > Storage*.
2. Choose the volume or folder and turn on **Reuse an existing database**.
3. Use an image of the **same Oracle version** and the same SID.

## Removing things

Removing a container never removes its volume or folders. Removing a volume is a separate action, and you must type its name.

> [!WARNING] Make a [backup](backup) before you remove a volume. There is no undo.
