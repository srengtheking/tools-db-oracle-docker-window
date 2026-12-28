# Acceptance checklist

For 2.0.0. Tick something only after it was really done, and write the result into [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Each release

- [ ] All tests pass on Windows, Apple Silicon and Intel (CI)
- [ ] Live test with a throwaway database, if the engine changed
- [ ] `build-release.ps1`, then `test-release.ps1 -Install` in a normal terminal
- [ ] Signatures and `SHA256SUMS.txt` checked again after uploading, with a fresh download
- [ ] `website/platforms.json` says only what was tested

## On a real Mac (Apple Silicon and Intel, each)

- [ ] The checksum is right; the DMG opens; dragging to *Applications* works
- [ ] First start: the warning, then *Open Anyway*. Second start: no warning
- [ ] Icon, menus, Cmd+Q, Cmd+C and Cmd+V, dark and light with the system
- [ ] Khmer text looks right in the menu, the guide and SQL results
- [ ] New connection to a server, save the password, close, open again: the password is still there, and *Keychain Access* has it
- [ ] SQL: query, change, rollback, commit. Export to CSV
- [ ] Docker Desktop is found when the program was started from Finder
- [ ] Intel: create a container from an existing image, back up, restore under another name
- [ ] Apple Silicon: the warning about the processor appears before a container is created
- [ ] A schedule runs at the planned minute, also with the program closed
- [ ] F1 and the User Guide
- [ ] Replacing the program with a newer one keeps the settings

## Before 2.0.0

- [ ] Oracle 19c: live test, and moving a schema from 12c to 19c
- [ ] A dump of several gigabytes
- [ ] Install for all users on Windows, and click through both installers
- [ ] Khmer texts read by a native speaker
- [ ] The owner approves the release
