# Troubleshooting

*Error Diagnostics* explains Oracle and Docker errors from pasted text and can check the active connection.

| Problem | What to do |
|---|---|
| Docker is not running | Start Docker Desktop. If it is in an unusual folder, set the Docker command in Settings |
| Creation stops at "if Docker Desktop asks to share a folder" | Answer Docker's question with Yes, or add the folder in Docker Desktop > Settings > Resources > File sharing |
| Port is already in use | Use the suggested port |
| ORA-01017 | Correct the password in Connections and press Test connection |
| ORA-28000 | The account is locked. An administrator runs `ALTER USER name ACCOUNT UNLOCK` |
| ORA-12514 | Wrong service name, or the database is still starting |
| ORA-39002, ORA-39070 | Oracle cannot write to the dump folder. Press *Detect folder* |
| ORA-39094 | Set Parallel workers to 1 |
| "This connection is not encrypted" | See *Network* in [Backup and restore](BACKUP_RESTORE.md) |
| ORA-01653, ORA-39171 | Add space in Tablespaces |
| Backup page says there is no dump folder | The container was created without one. Mappings can only be set when a container is created |
| Scheduled backup did not run, or the program says that Windows will not start it | Open Schedules and press *Repair Windows task*. Then look at Job History and at Task Scheduler, folder TUFU-DEV |

Logs: `%LOCALAPPDATA%\TUFU-DEV\TUFU DB Tools\logs`. For more detail set the environment variable `TUFU_DEBUG=1`.
