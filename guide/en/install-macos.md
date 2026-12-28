---
title: Install on a Mac
summary: The DMG for Intel or Apple Silicon, and the one-time approval by macOS.
category: start
order: 4
related: signatures,apple-silicon,install-docker
keywords: mac macos dmg gatekeeper intel arm64 apple silicon open anyway quarantine
---
> [!NOTE] The Mac version is new and has been tested less than the Windows version. The download page says what was tested.

## Choose a file

Open the Apple menu and *About This Mac*.

| It says | Take |
|---|---|
| Chip: Apple M1 or newer | `macOS-ARM64.dmg` |
| Processor: Intel | `macOS-Intel.dmg` |

## Install

1. Download the DMG and `SHA256SUMS.txt` from the same release on GitHub.
2. Check the file, as described in [Signatures and checksums](signatures).
3. Open the DMG and drag **TUFU DB Tools** to the **Applications** folder.
4. Open it from Applications. macOS says that it cannot check the program, because it is not registered with Apple.
5. Open *System Settings > Privacy & Security*, scroll down to the message about TUFU DB Tools and press **Open Anyway**. Confirm with your password.

You do this once for each version. It allows only this program.

> [!WARNING] Never turn off Gatekeeper for the whole computer, and never approve a program whose checksum is wrong.

## Passwords after an update

Passwords are kept in the macOS Keychain. After an update, macOS can ask whether the new version may read them. Choose **Always Allow**, otherwise a scheduled backup would wait for your answer.

## Uninstall

Turn off your backup schedules in the program, then drag it from Applications to the Bin. Settings, backups and Docker data stay.
