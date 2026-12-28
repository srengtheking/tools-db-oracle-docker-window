---
title: Khmer and Unicode
summary: Character sets, and why Khmer text turns into question marks.
category: unicode
order: 1
open: charset
pages: charset
related: restore,migration
keywords: khmer unicode al32utf8 al16utf16 nls_lang charset font question marks ora-12899
---
![The Khmer and Unicode page](charset.jpg)

## Two character sets

| Setting | Used for | Good value |
|---|---|---|
| `NLS_CHARACTERSET` | VARCHAR2, CHAR, CLOB | `AL32UTF8` |
| `NLS_NCHAR_CHARACTERSET` | NVARCHAR2, NCLOB | `AL16UTF16` |

`AL32UTF8` is Unicode and stores every language. `AL16UTF16` is Unicode too, and the usual value for the national types. Older sets such as `WE8MSWIN1252` cannot store Khmer in VARCHAR2.

## Look at your database

```sql
SELECT parameter, value
FROM   nls_database_parameters
WHERE  parameter IN ('NLS_CHARACTERSET', 'NLS_NCHAR_CHARACTERSET');
```

To see what is really stored:

```sql
SELECT DUMP('ខ្មែរ', 1016) FROM dual;
```

The page **Khmer and Unicode** does both, and tests a text there and back. Nothing is stored.

## What you see and what it means

| You see | Meaning |
|---|---|
| Boxes | The font is missing. The data is fine |
| `?` or `¿` | The text was converted to a set without Khmer. The original is lost and must be entered again |
| Strange letters | The program that saved the text used a wrong setting |

Other programs need `NLS_LANG` with `.AL32UTF8` at the end. TUFU DB Tools always uses Unicode.

## Length of columns

One Khmer character needs 3 bytes. `VARCHAR2(30 BYTE)` holds only 10 of them.

```sql
CREATE TABLE people (name VARCHAR2(100 CHAR));
```

If an import stops with **ORA-12899**, the text needs more bytes than the column has. Import the structure first, make the columns larger, then import the data.

## Import and export

- CSV files are written as UTF-8 with a mark that Excel understands.
- SQL files are read and saved as UTF-8.
- Data Pump stores the character set in the dump and converts on import. Going from Unicode to an old set loses Khmer.

> [!WARNING] TUFU DB Tools never changes the character set of a database, and you should not do it by hand. Create a new database with AL32UTF8 and move the data with [a backup and a restore](restore).
