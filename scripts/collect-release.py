"""
Finish a release folder: names, checksums and release notes. Publishes nothing.

  python scripts/collect-release.py 2.0.0 release/v2.0.0 --signing Development [--add FOLDER ...]

--add takes the files of another computer, for example the Mac files of the release workflow. Each must match the SHA256SUMS.txt
of its own folder. The notes describe only files that are there.
"""

import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {"Windows-x64-Setup.exe": "Windows 10 and 11, installer", "Windows-x64.msi": "Windows 10 and 11, MSI for many computers", "Windows-x64-Portable.exe": "Windows 10 and 11, without installing",
         "macOS-ARM64.dmg": "Mac with Apple M1 or newer, macOS 14 or newer", "macOS-Intel.dmg": "Mac with an Intel processor, macOS 15 or newer"}
CERTIFICATE = "TUFU-DB-Tools-CodeSigning.cer"
SIGNED = {
    "Development": "The Windows files are signed with the project's own certificate `CN=TUFU-DEV`. It is **not publicly trusted**: Windows shows *unknown publisher* and SmartScreen can warn. "
                   "The signature shows whether a file was changed after signing.",
    "Production": "The Windows files are signed with a certificate from a public authority and have a time stamp.",
    "None": "**The Windows files are not signed.** Check them with `SHA256SUMS.txt`."}
MAC = ("The Mac files have an *ad-hoc* signature: it shows damage, but not who made the program. They are **not notarized** and have no Apple Developer ID. "
       "macOS asks for approval at the first start: *System Settings > Privacy & Security > Open Anyway*. Do not turn off Gatekeeper.")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def sums(folder: Path) -> dict:
    lines = (folder / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    return {name: digest for digest, name in (line.split("  ", 1) for line in lines if line)}


def allowed(version: str) -> set:
    return {f"TUFU-DB-Tools-{version}-{end}" for end in FILES} | {CERTIFICATE}


def check(folder: Path, version: str):
    """Only known names, and every checksum right."""
    listed, there = sums(folder), {p.name for p in folder.iterdir()} - {"SHA256SUMS.txt"}
    if set(listed) != there:
        raise SystemExit(f"{folder}: SHA256SUMS.txt and the files differ: {sorted(set(listed) ^ there)}")
    if extra := there - allowed(version) - {"RELEASE_NOTES.md"}:
        raise SystemExit(f"{folder}: these files do not belong to a release of {version}: {sorted(extra)}")
    for name, digest in listed.items():
        if sha(folder / name) != digest:
            raise SystemExit(f"{name}: wrong checksum")


def write_sums(folder: Path):
    names = sorted(p.name for p in folder.iterdir() if p.name != "SHA256SUMS.txt")
    (folder / "SHA256SUMS.txt").write_text("".join(f"{sha(folder / n)}  {n}\n" for n in names), encoding="utf-8", newline="\n")


def notes(folder: Path, version: str, signing: str) -> str:
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"(?ms)^## {re.escape(version)}(?=[ \n])[^\n]*\n(.*?)(?=^## |\Z)", log)
    if not m or not m.group(1).strip():
        raise SystemExit(f"CHANGELOG.md has no section for {version}.")
    names = {end: f"TUFU-DB-Tools-{version}-{end}" for end in FILES}
    there = [end for end in FILES if (folder / names[end]).is_file()]
    windows, mac = any(e.startswith("Windows") for e in there), any(e.startswith("macOS") for e in there)
    rows = "".join(f"| `{names[end]}` | {FILES[end]} |\n" for end in there)
    missing = [FILES[e].split(",")[0] for e in ("Windows-x64-Setup.exe", "macOS-ARM64.dmg", "macOS-Intel.dmg") if e not in there]
    signed = "\n\n".join(([SIGNED[signing]] if windows else []) + ([MAC] if mac else []))
    if (folder / CERTIFICATE).is_file():
        signed += f"\n\n`{CERTIFICATE}` is the public certificate, for comparing. You do not need to install it. Its thumbprint is `{hashlib.sha1((folder / CERTIFICATE).read_bytes()).hexdigest().upper()}`."
    return (f"# TUFU DB Tools {version}\n\n## Files\n\n| File | For |\n|---|---|\n{rows}\n" + (f"Not in this release: {', '.join(missing)}.\n\n" if missing else "")
            + f"{m.group(1).strip()}\n\n## Signatures\n\n{signed}\n\n## Check a download\n\nCompare the result with `SHA256SUMS.txt`.\n\n"
            + (f"```powershell\nGet-FileHash .\\{names[next(e for e in there if e.startswith('Windows'))]}\n```\n\n" if windows else "")
            + (f"```bash\nshasum -a 256 {names[next(e for e in there if e.startswith('macOS'))]}\n```\n" if mac else "")).rstrip() + "\n"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("version")
    a.add_argument("folder", type=Path)
    a.add_argument("--signing", choices=SIGNED, required=True)
    a.add_argument("--add", type=Path, action="append", default=[])
    a = a.parse_args()
    for source in a.add:
        check(source, a.version)
        for f in source.iterdir():
            if f.name in ("SHA256SUMS.txt", "RELEASE_NOTES.md"):
                continue
            if (a.folder / f.name).exists():
                raise SystemExit(f"{f.name} is already in {a.folder}. Nothing was replaced.")
            shutil.copyfile(f, a.folder / f.name)
    if not any((a.folder / f"TUFU-DB-Tools-{a.version}-{end}").is_file() for end in FILES):
        raise SystemExit(f"{a.folder} has no program of {a.version}.")
    (a.folder / "RELEASE_NOTES.md").write_text(notes(a.folder, a.version, a.signing), encoding="utf-8", newline="\n")
    write_sums(a.folder)
    check(a.folder, a.version)
    print(f"{len(sums(a.folder))} files with checksums in {a.folder}. Nothing was published.")


if __name__ == "__main__":
    sys.exit(main())
