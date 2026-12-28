# About

TUFU DB Tools is a desktop program for people who work with Oracle databases. TUFU-DEV makes it for daily work with Oracle 12c and 19c, in Docker or on a server.

## How it works

- It runs on your own computer, on Windows and macOS. There is no account and no server of ours.
- It speaks to Docker through the `docker` command, and to Oracle directly. An Oracle Client is not needed for Oracle 12.1 and newer.
- Backups and restores use Oracle Data Pump, Oracle's own tool.
- It is written in Python with PySide6. The code is on [GitHub](https://github.com/srengtheking/tools-db-oracle-docker-window).

## What is tested

The project writes down what was really tested and what was not: [project status](https://github.com/srengtheking/tools-db-oracle-docker-window/blob/main/docs/PROJECT_STATUS.md). The page *Downloads* shows the same for each file.

## Signatures

The project has no paid certificate from Microsoft's or Apple's partners. The systems therefore warn about an unknown maker. [What that means, and how to check a file](signatures)

## Trademarks

This is an independent project. Oracle, Docker, Microsoft, Windows, Apple and macOS are names of their owners, who did not make or approve it. You need your own licence for Oracle Database.

## Questions and problems

Write an [issue on GitHub](https://github.com/srengtheking/tools-db-oracle-docker-window/issues). Issues are public: never include passwords, server names or data.
