---
title: Database Explorer
summary: Look at tables, views, code and data without changing anything.
category: connect
order: 4
open: explorer
pages: explorer
related: sql-workspace,administration
keywords: explorer browse table column index constraint view package procedure trigger ddl data export generate select
---
The Explorer only reads. Nothing on this page can change the database.

## Find something

1. Open **Explorer**. The active connection is shown at the top.
2. Open a schema, then a kind of object, for example *Tables*. The number in brackets says how many there are.
3. Type a part of the name in the filter to shorten the list.

You see only what your database user may see. If a schema is missing, the user has no rights on it.

## What a table shows

| Tab | Content |
|---|---|
| Columns | Name, type, and whether it may be empty |
| Constraints | Primary, foreign and unique keys, and checks |
| Data | The rows, page by page |
| DDL | The statement that would create the object |

Views, packages, procedures and triggers show their source under *DDL*.

## Go on from here

- **Generate SELECT** opens a query for this table in *SQL Workspace*.
- **Export data…** writes the table to CSV or Excel. It runs as a job, so you can go on working.
- **Copy name** copies `SCHEMA.TABLE`.

> [!NOTE] An exported file contains the data in readable form. Keep it as safe as the database itself.
