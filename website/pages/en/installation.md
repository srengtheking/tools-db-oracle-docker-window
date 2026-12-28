# Installation

## 1. Take the right file

| Your computer | File |
|---|---|
| Windows 10 or 11 | `Windows-x64-Setup.exe` |
| Windows, for many computers | `Windows-x64.msi` |
| Windows, without installing | `Windows-x64-Portable.exe` |
| Mac with Apple M1 or newer | `macOS-ARM64.dmg` |
| Mac with an Intel processor | `macOS-Intel.dmg` |

The page *Downloads* shows which files are published, and what was tested.

## 2. Check the file

Compare its SHA-256 with the one on the page *Downloads*. [How to do that](signatures)

## 3. Install

- [Install on Windows](install-windows)
- [Install on a Mac](install-macos)

## 4. Docker, if you want a local database

- [Install Docker Desktop](install-docker)
- [Connect without Docker](without-docker), if your database is on a server

## From the source code

You need Python 3.15.

```bash
git clone https://github.com/srengtheking/tools-db-oracle-docker-window.git
cd tools-db-oracle-docker-window
python -m pip install -r requirements.txt
python main.py
```
