---
title: Health and monitoring
summary: Is the database well, and who is waiting for whom?
category: connect
order: 6
open: dbmon
pages: health,dbmon
related: ora-00257,ora-01653,docker-manage
keywords: health monitor session blocking lock wait performance archive log fast recovery area storage sga pga invalid objects
---
Both pages only read. They use views that need no extra Oracle license pack.

## Database Health

Press **Run Health Check**. It looks at the instance, sessions that wait for a lock, full tablespaces, invalid objects, pluggable databases, archive logs, the recovery area and the character set.

A line says *warning* when something needs a look, and *fail* when it needs help soon. *This user may not read …* is not an error of the database: the user has too few rights to see it.

## Database Monitor

| Tab | What it shows |
|---|---|
| Active Sessions | Who is connected, what they wait for, and who blocks them |
| Storage | How full the tablespaces are |
| Archive Log | Archive mode, destinations and the recovery area |
| Performance | Counters since the start, and per second now |

The page refreshes itself only while you look at it. Turn off **Refresh automatically** to keep a picture still.

## A session is blocked

The column *Blocked by* has the SID of the session that holds the lock. Usually somebody changed a row and has not pressed *Commit* or *Rollback*. Ask that person first. The program does not end sessions of others.

```sql
SELECT sid, serial#, username, blocking_session, event, seconds_in_wait
FROM   v$session
WHERE  blocking_session IS NOT NULL;
```

## The recovery area is nearly full

Do not delete archive logs by hand. Read [ORA-00257](ora-00257).
