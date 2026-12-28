# Release

1. Run all tests, and the [live test](TESTING.md) if the engine changed. Record the result in [PROJECT_STATUS.md](PROJECT_STATUS.md).
2. Set the version in `app/__init__.py` (the only place), rename *Unreleased* in `CHANGELOG.md`, and correct README and PROJECT_STATUS. `tests/test_release.py` finds what was forgotten.
3. Commit. Then build:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\build-release.ps1 -Version "2.0.0" -SigningMode Development
   ```

   The files are in `release\v2.0.0`. Nothing is published. Without Inno Setup and WiX add `-SkipInstallers`.
4. Test the installers on a computer where the program is not installed. Use a normal terminal: programs such as packaged desktop applications give their children a private copy of the registry, and then the two installers do not see each other.

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\test-release.ps1 -Version "2.0.0" -SigningMode Development -Install
   ```

5. Push the tag `v2.0.0`. The workflow *Release* checks it, waits for your approval (environment `release`), builds and tests on Windows, Apple Silicon and Intel, and makes a **draft**.

   | Signing | Windows files in the draft |
   |---|---|
   | Development (normal) | None, because the key is only on your computer. Go on with step 6 |
   | Production | Signed. Fails when the secrets are missing |
   | None | Unsigned, and the notes say so |

6. Add your signed Windows files. Download the artifacts `macos-15` and `macos-15-intel` of the workflow, unpack each into its own folder, check out the tag, and build with them:

   ```powershell
   powershell -ExecutionPolicy Bypass -Command "& scripts\build-release.ps1 -Version 2.0.0 -SigningMode Development -MacFiles C:\mac\arm, C:\mac\intel"
   ```

   Every Mac file is checked against its own `SHA256SUMS.txt`. The folder `release\v2.0.0` then has all files, one new `SHA256SUMS.txt`, one `release-metadata.json`, and the release notes.
7. In the draft on GitHub, replace `SHA256SUMS.txt`, `release-metadata.json` and `RELEASE_NOTES.md`, add the Windows files, and copy the notes into the text.
8. **Check what was uploaded**: download all files of the draft into an empty folder and compare.

   ```powershell
   python -c "import runpy,pathlib,sys; runpy.run_path('scripts/collect-release.py')['check'](pathlib.Path(sys.argv[1]), sys.argv[2]); print('ok')" C:\download 2.0.0
   ```

9. Write into `website/platforms.json` what was tested. Publish the draft. Then bring the website up to date: [WEBSITE.md](WEBSITE.md), *After a release*.

`release-metadata.json` says for every file: version, platform, size, SHA-256, and the signature that was read from the file itself. An unexpected signature stops the release. The website takes its signature texts from there.

An existing tag or release is never replaced. Correct a mistake with a new version.

## Set up once on GitHub

*Settings > Environments > New environment* `release`: add yourself as required reviewer, allow only tags `v*`, and add signing secrets there if you use them ([CODE_SIGNING.md](CODE_SIGNING.md)). For the website: [WEBSITE.md](WEBSITE.md). `ci.yml` runs for every push and pull request without secrets. It also does the parts of this process that need no tag: unsigned installers are built, installed for one user and for all users, and removed, and the Mac files are collected with their metadata.

Release assets never contain passwords, settings, dumps, Oracle images or private keys. `check_secrets.py` and `test-release.ps1` check this.

## Tool versions

Python packages: `requirements-lock.txt` and `requirements-lock-macos.txt`, with the same versions. Inno Setup and WiX: `scripts/install-build-tools.ps1`, with their checksums. GitHub actions are fixed by commit.
