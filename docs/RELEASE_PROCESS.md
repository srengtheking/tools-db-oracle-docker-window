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
   powershell -ExecutionPolicy Bypass -File scripts\test-release.ps1 -Version "2.0.0" -Install
   ```

5. Publish, one of:
   - **GitHub Actions**: push the tag `v2.0.0`. The workflow builds, signs and tests again on a clean computer and makes a **draft**. It needs the production signing secrets, or a manual start with signing *None*. A person checks and publishes the draft.
   - **By hand**: create a release on GitHub for the tag and add the files of `release\v2.0.0`.

An existing tag or release is never replaced. Correct a mistake with a new version.

## Set up once on GitHub

*Settings > Environments > New environment* `release`: add yourself as required reviewer, allow only tags `v*`, and add the signing secrets there. `ci.yml` runs for every push and pull request without secrets.

Release assets never contain passwords, settings, dumps, Oracle images or private keys. `check_secrets.py` and `test-release.ps1` check this.

## Tool versions

Python packages: `requirements-lock.txt`. Inno Setup and WiX: `release.yml`, with their checksums. GitHub actions are fixed by commit.
