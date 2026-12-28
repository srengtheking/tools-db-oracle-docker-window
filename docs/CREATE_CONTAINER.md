# Create Container wizard

**Quick Create** is the first view: image, name, password, port, volume, dump folder, then *Review and create*. *Advanced options* opens the nine steps with the same values; both use the same checks and the same engine.

Steps: Image, Database, Ports, Storage, Resources, Advanced, Checks, Review, Create.

1. **Image**: any Oracle image on the computer, for example `hunsreng/oracle12c:tufu`. Nothing is downloaded. The application reads the image's start scripts in a throwaway container without network to learn which settings it supports.
2. **Database**: SID, PDB, password, character set. AL32UTF8 is the default because it stores Khmer.
3. **Ports**: only this computer can connect by default (`127.0.0.1`). Used ports are detected and a free one is suggested.
4. **Storage**: a Docker volume is recommended for the database. A Windows folder is needed for dump files: without it, backup and restore do not work.
5. **Checks**: every problem is listed before anything is created.
6. **Review**: the equivalent `docker create` command, PowerShell script and Compose file, without passwords.
7. **Create**: progress comes from Oracle's own output. On the test computer a 12.2 database took about 5 minutes. The database is called **ready** only after a real login; otherwise the page says which stage is missing, and *Continue waiting and test again* goes on without creating anything.

## Existing databases are safe

Storage that is not empty is refused for a new database, even if it only holds an unfinished one. To use it, choose **Reuse an existing database**. A failed container is kept so that its log can be read.

## Password

The official image creates a random first password. The application replaces it through `docker exec` standard input, so your password is not in `docker inspect`. The optional setting to pass it as a variable makes it visible there.

## "Docker Desktop asks to share a folder"

With Docker Desktop's file sharing list, Docker asks once for each new Windows folder. Choose **Yes**. Creation waits for this answer and stops after 3 minutes without one.
