---
title: Find the reason of a problem
summary: Where to look first, and how to read an Oracle error.
category: trouble
order: 1
open: diagnostics
pages: diagnostics,logs
related: docker-not-running,container-startup,ora-01017
keywords: error help problem log diagnose
---
## Three quick checks

1. Open **Error Diagnostics** and press **Check active connection**. It tests Docker, the container, the port, the listener and the login, and stops at the first failure. It changes nothing.
2. Paste an error or a whole log there. Known errors are explained.
3. Type an error number in the search of this guide, for example `ORA-12514`.

## Read an Oracle error

Oracle often prints several lines. The **first** ORA line from the top is usually the reason, or the last one in a list that starts with *ORA-06512*. General lines such as ORA-39002 only say that something went wrong: read the next lines.

## Logs

**Logs** shows the messages of the program, **Job History** the full log of each backup and restore. Passwords are always hidden. Still, read a log before you send it to somebody: names of servers and tables are in it.

## Never do this to repair a database

- delete archive logs, redo logs or data files by hand
- remove a volume to "start fresh" without a backup
- change the character set
- create a new container over old database files
