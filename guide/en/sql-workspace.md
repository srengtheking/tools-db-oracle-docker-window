---
title: SQL Workspace
summary: Run queries, read results, commit or roll back.
category: connect
order: 3
open: sql
pages: sql
related: connections,shortcuts
keywords: query select commit rollback tab session export csv excel script editor
---
![A query with Khmer results](sql.jpg)

## Your first query

1. Open **SQL Workspace**.
2. Write:

   ```sql
   SELECT 'Hello TUFU DB Tools' FROM dual;
   ```

3. Press **Run**, or **Ctrl+Enter** (**Cmd+Enter** on a Mac). The result appears below, with the number of rows and the time.

*Run* executes the statement at the cursor, or the marked text. **F5** runs the whole script.

## Commit and rollback

Auto-commit is off. After `INSERT`, `UPDATE` or `DELETE` the change is visible only in this tab until you decide:

- **Commit** saves it for everybody.
- **Rollback** undoes everything since the last commit.

```sql
UPDATE employees SET city = 'Phnom Penh' WHERE id = 10;
-- look at the result first, then press Commit or Rollback
```

> [!WARNING] `CREATE`, `ALTER`, `DROP` and `TRUNCATE` commit by themselves. Oracle cannot undo them. The program says so before it runs them after an open change.

## Tabs

Every tab has its own session. Work that is not committed in one tab does not affect another. Opening another page, the guide, another style or language changes nothing in your tabs. If you choose another connection for a tab with open changes, the program asks *Commit*, *Rollback* or *Cancel*.

## Read-only connections

Queries run in a read-only transaction, and changes are refused with a clear message.

## Results

- *Max rows* limits what is loaded, so a large table does not fill the memory.
- **Export CSV** and **Export Excel** write the result. Khmer text opens correctly in Excel.
- **History** lists earlier statements.

## Limits

SQL*Plus commands such as `SPOOL` or `SET` are not supported. Bind variables and parameters are not asked for.
