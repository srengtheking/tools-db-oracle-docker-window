---
title: What TUFU DB Tools does
summary: One window for Oracle databases, Docker containers, SQL and backups.
category: start
order: 1
open: dashboard
pages: dashboard,start
related: requirements,first-container,connections
keywords: overview introduction about features
---
TUFU DB Tools is a desktop program for people who work with Oracle databases. It runs on Windows and macOS and brings together what otherwise takes several tools and many commands.

![The dashboard](dashboard.jpg)

## What you can do

| Task | Where |
|---|---|
| Create an Oracle database in Docker | [Create Container](first-container) |
| Connect to a database on this computer or on a server | [Connections](connections) |
| Write and run SQL | [SQL Workspace](sql-workspace) |
| Save a database or a schema to a file | [Back Up](backup) |
| Load a dump file | [Restore](restore) |
| Copy schemas between two databases | [Schema Migration](migration) |
| Back up every night | [Schedules](scheduler) |
| Check that Khmer text is stored correctly | [Khmer and Unicode](khmer-unicode) |

## Two ways to work

1. **With Docker.** The program creates and manages an Oracle database on your own computer. You need Docker Desktop and an Oracle image.
2. **Without Docker.** You connect to an Oracle database that already runs somewhere. See [Connect without Docker](without-docker).

## What it does not do

- It does not contain Oracle software. You need your own Oracle image and the right to use it.
- It does not send your data anywhere. There is no account and no cloud service.
- It does not replace RMAN. Its backups are logical exports made by Oracle Data Pump.

> [!TIP] Press **F1** on any page to open the guide for that page.
