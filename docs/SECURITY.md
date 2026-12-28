# Security

## Passwords

- Saved in **Windows Credential Manager** (`TUFU-DB-Tools/<profile>`), which Windows protects with your account. Programs that run as you can also read them. They are not in `config.json` and not in exported profiles.
- Given to SQL*Plus and Data Pump through standard input, not on the command line. Data Pump reads them from a temporary file in the container that only its user can read and that is deleted afterwards.
- Hidden in logs, previews and job history. Masking only hides them on screen; it is not encryption.
- Passwords given to a new container are not visible in `docker inspect` unless you choose the variable option.

## Input

Oracle names, container names, images and file names are checked against strict patterns. Docker gets argument lists. SQL uses bind variables, or quoted names where Oracle does not allow binds.

## Network

New containers listen on `127.0.0.1` only. Containers made earlier can still be open to the network (`0.0.0.0`); see the Ports column.

A dump travels to or from another server only over an encrypted connection, or after you accepted the risk. TLS connections always check the certificate and the name of the server.

## Known limits

- Releases are signed with a self-signed certificate unless their notes say otherwise. Windows does not trust it by itself ([CODE_SIGNING.md](CODE_SIGNING.md)).
- *Include*, *Exclude* and *Remap datafile* are given to Data Pump as you type them (line breaks are refused).
- A `config.json` from version 1 still holds plain passwords until you delete it.
- Dump files are not encrypted.
