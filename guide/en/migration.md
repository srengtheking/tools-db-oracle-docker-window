---
title: Copy schemas to another database
summary: From one container to another, with a comparison at the end.
category: backup
order: 4
open: migration
pages: migration
related: backup,restore,khmer-unicode
keywords: migrate 12c 19c copy compare row count upgrade
---
Schema Migration exports schemas from one database, imports them into another, and compares the result. The source is only read.

## Before you start

- Both databases run in containers **on this computer** and both have a dump folder.
- You have a connection for each.

## Steps

1. Choose **From** and **To**.
2. Press **List schemas** and select one or more. Oracle's own schemas are not offered.
3. Enter new names if needed, for example `HR:HR_TEST`.
4. Press **Check compatibility**. It compares versions, character sets, tablespaces and existing schemas. Solve everything marked *fail*.
5. Press **Start migration**.
6. Read the comparison: objects, invalid objects and the row count of every table. **Save report** keeps it.

Tables that already exist in the target are skipped, never overwritten, and reported as a difference.

## Limits

- An export of a newer Oracle version cannot simply be loaded into an older one.
- Schemas only: no users' roles outside the schemas, no jobs of SYS, no database links' remote sides.
- Proven so far: within one Oracle 12.2 database. Moving from 12c to 19c uses the same steps but **has not been tested yet**. Test it with a copy first.
