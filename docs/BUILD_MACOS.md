# Building for macOS

A Mac program can only be built on a Mac, and each kind of Mac builds its own.

```bash
bash scripts/build-macos.sh
```

It makes its own Python environment in `build/venv-macos`, runs all tests, builds `dist/TUFU DB Tools.app` from the same `build/TUFU-DB-Tools.spec` as Windows, checks the ad-hoc signature, makes the DMG with a link to *Applications*, and starts the program from the mounted DMG to open every page. Result: `release/macos/` with `SHA256SUMS.txt`. Nothing is published.

| Needs | |
|---|---|
| Python 3.15 | From python.org, or set `PYTHON=/path/to/python3` |
| Intel only | Homebrew with `openssl@3`, and Rust: *cryptography* has no ready package for Intel Macs and is compiled |

- Packages: `requirements-lock-macos.txt`, with the same versions as Windows.
- The minimum system comes from Qt (macOS 14) and, on Intel, from the compiled OpenSSL (macOS 15).
- Icon: `python scripts/make-icns.py` makes `TUFU-DB-Tools.icns` from the PNG, on every system.
- `ci.yml` does all this on GitHub for each push, on Apple Silicon and Intel. The DMGs are kept there for 7 days as `test-build-macos-...`: a friend with a Mac can test them before a release.

## Signature

`codesign --verify --deep --strict` must pass, and the signature must be `adhoc`. With a paid Apple membership you could sign with a Developer ID and notarize; the project does not need it.
