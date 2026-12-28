---
title: Install on Windows
summary: Setup EXE, MSI or the portable file: which one to take and how to check it.
category: start
order: 3
related: signatures,install-docker,requirements
keywords: exe msi portable setup install uninstall update upgrade windows
---
## Choose a file

| File name ends with | For |
|---|---|
| `Windows-x64-Setup.exe` | Most people. No administrator rights needed |
| `Windows-x64.msi` | Companies that distribute software |
| `Windows-x64-Portable.exe` | Using it without installing. It needs several seconds to start |

Take either the Setup EXE or the MSI, not both.

## Install

1. Download the file and `SHA256SUMS.txt` from the same release on GitHub.
2. Check the file, as described in [Signatures and checksums](signatures).
3. Open the file. Windows may say that the publisher is unknown. Continue only if the checksum was right.
4. Follow the steps. A desktop shortcut is optional.
5. Start **TUFU DB Tools** from the Start menu.

## Update

Close the program and install the new version over the old one. Settings, connections, saved passwords and schedules stay. An older version is refused, so you cannot downgrade by mistake.

## Uninstall

Open *Windows Settings > Apps*, choose TUFU DB Tools and press *Uninstall*. These things stay on your computer:

- settings, connections, logs and saved passwords
- backup files
- Docker containers, volumes and images
