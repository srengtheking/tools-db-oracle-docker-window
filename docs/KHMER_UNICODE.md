# Khmer and Unicode

- **AL32UTF8** stores Khmer in VARCHAR2, CHAR and CLOB. A single-byte set such as WE8MSWIN1252 does not: text becomes `?` and cannot be recovered. NVARCHAR2 and NCLOB still work there.
- One Khmer character takes 3 bytes. `VARCHAR2(30 BYTE)` holds 10 characters: use `VARCHAR2(30 CHAR)`.
- *Character Set and Unicode* shows the settings and can test a round trip with a temporary value.
- **The character set of an existing database is never changed.** Create a new AL32UTF8 database, move the schemas with Schema Migration, and test.
- Imports from a single-byte database can fail with ORA-12899 because the text needs more bytes.
- Windows folders with Khmer names and spaces are passed correctly to Docker. Data Pump file names must be plain letters and digits.
- CSV files are written with a UTF-8 mark so that Excel shows Khmer.
