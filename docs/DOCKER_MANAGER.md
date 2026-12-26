# Docker management

| Page | What it does |
|---|---|
| Containers | Start, stop, restart, logs, test Oracle, SQL*Plus, rename, change limits, clone settings, remove |
| Docker Images | List, inspect, tag, pull, import from TAR, export, remove |
| Volumes, Networks | List, create, remove when unused |
| Docker Settings | Engine state, WSL2, resources, Oracle Listener ports. Docker's own settings are only shown |

## Protection

- **Removing a container never removes its volume or Windows folders**, and never uses force: the container must be stopped.
- **Database inside the container**: if no volume or folder is mapped to the data folder, the database files exist only in the container. The application warns, and removal requires typing the name. Mapping only `.../oradata/dpdump` does not protect the database.
- Removing a volume is a separate action with its own typed confirmation.
- Stop and restart give Oracle 120 seconds to shut down.
- Image names, container names and folders are validated and passed as separate arguments.
