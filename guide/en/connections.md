---
title: Connect to a database
summary: Host, port, service name, password, and how to test them.
category: connect
order: 1
open: connections
pages: connections,explorer,users,tablespaces,health,dbmon
related: tls,without-docker,ora-01017,ora-12514
keywords: connection profile sid service name host port password credential keychain
---
![The Connections page](connections.jpg)

## Create a connection

1. Open **Connections** and press **New connection**.
2. Fill in the fields:

   | Field | Example | Meaning |
   |---|---|---|
   | Host | `localhost` | The computer with the database |
   | Port | `1521` | The port of the Oracle listener |
   | Service name or SID | `ORCLPDB1` | The database behind the listener |
   | Username | `system` | The database user |

3. For a database in Docker on this computer, open *Docker container and dump folder*, choose the container and press **Detect folder**. Backups need it.
4. Press **Test connection**. It makes a real login and shows the version.
5. Press **Save**, then **Use this connection**. All pages now use this database.

## Service name or SID

Use the **service name**. A pluggable database can only be reached by its service name, for example `ORCLPDB1`. Use the SID only for old databases without one.

## Where the password is kept

::: windows
In Windows Credential Manager, encrypted for your Windows account.
:::

::: macos
In the macOS Keychain, encrypted for your Mac account.
:::

It is never written to the settings file, logs or exports. If the system refuses to store it, the program tells you and keeps it only until you close it.

## Protect important databases

- **Environment: Production** adds a red border and asks for the name before changes.
- **Read-only** blocks every change made by this program. It protects against mistakes. It is not a security barrier: for that, use a database user with few rights.

## When it does not work

A refused password is not sent again on its own, so the program cannot lock the account. Read [ORA-01017](ora-01017), [ORA-12514](ora-12514) or [ORA-12541](ora-12541).
