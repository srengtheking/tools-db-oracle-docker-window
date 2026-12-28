# Installation on macOS

> Not tested on a real Mac yet. GitHub can build and start it on both kinds of Mac, but nobody has used it there. See [PROJECT_STATUS](PROJECT_STATUS.md).

| Your Mac | File | Needs |
|---|---|---|
| Apple M1 or newer | `TUFU-DB-Tools-<version>-macOS-ARM64.dmg` | macOS 14 or newer |
| Intel | `TUFU-DB-Tools-<version>-macOS-Intel.dmg` | macOS 15 or newer |

*Apple menu > About This Mac* shows *Chip* (Apple) or *Processor* (Intel).

1. Compare the download with the line in `SHA256SUMS.txt`:

   ```bash
   shasum -a 256 ~/Downloads/TUFU-DB-Tools-*.dmg
   ```

2. Open the DMG and drag **TUFU DB Tools** to **Applications**. Eject the DMG.
3. Open the program. macOS says that it cannot check the developer. Close the message, open *System Settings > Privacy & Security*, and choose **Open Anyway** for TUFU DB Tools. This is needed once for each version.

The program has an ad-hoc signature: it shows damage, but not who made it. It is not notarized by Apple and has no Developer ID. Approve it only when the checksum is right and you trust the person who gave it to you. **Never turn off Gatekeeper for the whole computer**; it is not needed.

macOS can also ask for access to the Keychain (saved database passwords), to folders that you choose for dumps, and to the local network.

## Where things are

| | |
|---|---|
| Settings, jobs, schedules | `~/Library/Application Support/TUFU-DEV/TUFU DB Tools` |
| Passwords | Keychain, entries of *TUFU DB Tools* |
| Schedules | `~/Library/LaunchAgents/com.tufu-dev.db-tools.backup.*.plist` |

## Remove

Turn off the schedules in the program first, then move it from *Applications* to the Trash. Settings, passwords, backups and Docker data stay.
