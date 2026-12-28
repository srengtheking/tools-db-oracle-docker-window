# Acceptance checklist

For 2.0.0. Tick something only after it was really done, and write the result into [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Each release

- [ ] All tests pass on Windows, Apple Silicon and Intel (CI)
- [ ] Live test with a throwaway database, if the engine changed
- [ ] `build-release.ps1`, then `test-release.ps1 -Install` in a normal terminal
- [ ] Signatures and `SHA256SUMS.txt` checked again after uploading, with a fresh download
- [ ] `website/platforms.json` says only what was tested
- [ ] `python scripts/build-site.py --check` passes, and after publishing the *Downloads* page shows every file with its own signature

## On a real Mac

For the owner of a Mac. No experience with Oracle is needed for part 1. Never use a real database for these tests.

First write down: *Apple menu > About This Mac* (chip or processor, macOS version), and the name of the DMG file. *Apple M…* needs `macOS-ARM64`, *Intel* needs `macOS-Intel`.

**Part 1: the program, 20 minutes**

1. - [ ] In *Terminal*: `shasum -a 256 ~/Downloads/TUFU-DB-Tools-*.dmg`. The result is the same as in `SHA256SUMS.txt`. If not, stop here.
2. - [ ] The DMG opens. *TUFU DB Tools* can be dragged to *Applications*.
3. - [ ] The first start is stopped by macOS. *System Settings > Privacy & Security > Open Anyway* starts it. Never turn off Gatekeeper for the whole computer.
4. - [ ] After Cmd+Q the second start shows no warning.
5. - [ ] The icon in the Dock is sharp. The menus at the top of the screen work.
6. - [ ] *Appearance*: Solid, Liquid Glass and Classic, each dark and light. With *System*, the program follows macOS.
7. - [ ] Khmer: change the language. Letters in the menu and in the User Guide are complete and not cut off.
8. - [ ] F1 opens the User Guide. Search, a click on a picture, the button *Topics*.
9. - [ ] A small window and a full screen: nothing is cut off.
10. - [ ] *Getting Started*: Docker Desktop is found, or the program says clearly that it is not installed.

**Part 2: with a test database, on a server or in Docker**

11. - [ ] New connection, *Test connection*, save the password. After Cmd+Q and a new start the password is still there. *Keychain Access* has an entry *TUFU DB Tools*.
12. - [ ] SQL: a query, a change, rollback, commit, export to CSV. Cmd+C and Cmd+V work.
13. - [ ] Back up one schema, then restore it under a new name. Khmer text in it is unchanged.
14. - [ ] A schedule runs at the planned minute, also when the program is closed.
15. - [ ] Apple Silicon: creating a container from an Intel image shows a warning first, and nothing starts without your choice.
16. - [ ] Intel: create a container from an existing image until the database is ready.
17. - [ ] A newer version dragged over the old one keeps the settings.

**Send back**: the numbers that did not work, with a screenshot, and the text of the page *Logs*. Read it before you send it: passwords are masked, but it can hold names of servers.

## Before 2.0.0

- [ ] Oracle 19c: live test, and moving a schema from 12c to 19c
- [ ] A dump of several gigabytes
- [ ] Install for all users on Windows, and click through both installers
- [ ] Khmer texts read by a native speaker
- [ ] The owner approves the release
