# Windows and macOS

Everything that differs between the systems is in `app/system`. The rest of the program asks `system.current` and never the name of the system.

| Need | Windows (`windows.py`) | macOS (`macos.py`) |
|---|---|---|
| Settings and logs | `%LOCALAPPDATA%\TUFU-DEV` | `~/Library/Application Support/TUFU-DEV` |
| Passwords | Credential Manager | Keychain, called directly: no password in a command line |
| Schedules | Task Scheduler | launchd agents of the user |
| Memory, processor, dark mode | Windows API | `sysctl` and Mach calls, `defaults` |
| Docker Desktop | Program Files | `/Applications`, and the usual places of the `docker` command, because programs started from Finder have a short `PATH` |
| Commands to copy | PowerShell | zsh |
| Words | "Explorer", "Task Scheduler" | "Finder", "launchd", through `system.words` |

- `base.py` has the rules of all POSIX systems and says what each system must offer.
- No supported store for passwords: they are kept in memory only, never in a file.
- The tests run every platform rule on every computer. Only the real Keychain and launchd need a Mac (`TestRealMac`).

## Processors and images

`container_spec.check_architecture` compares the image with the Docker engine. A different processor stops the creation, unless the user ticks emulation; then `--platform` is passed. See [APPLE_SILICON.md](APPLE_SILICON.md).

## Adding something

Put a new difference into `System` in `base.py`, write it for both systems, and test it in `tests/test_platform.py`. Texts with system words go through `t()`, which replaces them.
