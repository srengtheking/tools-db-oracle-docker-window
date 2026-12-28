"""
Finish a release folder: names, metadata, checksums and release notes. Publishes nothing.

  python scripts/collect-release.py 2.0.0 release/v2.0.0 --signing Development [--add FOLDER ...]

release-metadata.json says for each file how it is really signed. That is read from the file itself: Windows files on Windows,
Mac files on a Mac. A file from another computer brings its own entry, which counts only when the SHA-256 is the same.
When the real signature is not the expected one (--signing), the script stops.

--add takes the files of another computer, for example the Mac files of the release workflow. Each must match the SHA256SUMS.txt
of its own folder. The notes describe only files that are there.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {"Windows-x64-Setup.exe": "Windows 10 and 11, installer", "Windows-x64.msi": "Windows 10 and 11, MSI for many computers", "Windows-x64-Portable.exe": "Windows 10 and 11, without installing",
         "macOS-ARM64.dmg": "Mac with Apple M1 or newer, macOS 14 or newer", "macOS-Intel.dmg": "Mac with an Intel processor, macOS 15 or newer"}
CERTIFICATE = "TUFU-DB-Tools-CodeSigning.cer"
METADATA = "release-metadata.json"
MODES = ("Development", "Production", "None", "Ad-hoc", "Developer ID")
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
    return {f"TUFU-DB-Tools-{version}-{end}" for end in FILES} | {CERTIFICATE, METADATA}


# ---- how a file is really signed ---------------------------------------

def windows_mode(found: dict, thumbprint: str) -> str:
    """found: what Get-AuthenticodeSignature says. Anything unclear is an error, never a guess."""
    status = found["status"]
    if status == "NotSigned" and not found["thumbprint"]:
        return "None"
    if found["subject"] == found["issuer"] and found["thumbprint"] == thumbprint and status in ("Valid", "UnknownError", "NotTrusted"):
        return "Development"                      # "UnknownError" is only the root that nobody trusts; a changed file is "HashMismatch"
    if status == "Valid" and found["subject"] != found["issuer"] and found["timestamp"]:
        return "Production"
    raise SystemExit(f"{found['name']}: the signature is not acceptable: {status}, {found['subject'] or 'no signer'} {found['thumbprint']}")


def release_thumbprint() -> str:
    return re.search(r'ReleaseThumbprint = "([0-9A-F]{40})"', (ROOT / "scripts" / "common.ps1").read_text(encoding="utf-8")).group(1)


def inspect_windows(path: Path) -> dict:
    script = ("$ErrorActionPreference='Stop'; $s=Get-AuthenticodeSignature -LiteralPath $env:TUFU_FILE; $c=$s.SignerCertificate; "
              "[Console]::Out.Write((ConvertTo-Json -Compress @{status=[string]$s.Status; subject=$(if($c){$c.Subject}else{''}); issuer=$(if($c){$c.Issuer}else{''}); "
              "thumbprint=$(if($c){$c.Thumbprint}else{''}); timestamp=[bool]$s.TimeStamperCertificate}))")
    # Without the module path of PowerShell 7, when this was started from there: Windows PowerShell cannot load those modules
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    run = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=120, env={**env, "TUFU_FILE": str(path.resolve())})
    if run.returncode:
        raise SystemExit(f"{path.name}: the signature could not be read: {run.stderr.strip()[:300]}")
    found = {**json.loads(run.stdout), "name": path.name}
    return {"mode": windows_mode(found, release_thumbprint()), "signer": found["subject"], "thumbprint": found["thumbprint"], "timestamp": found["timestamp"]}


def inspect_mac(path: Path) -> dict:
    """Opens the DMG and asks codesign about the program inside."""
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["hdiutil", "attach", str(path), "-quiet", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", folder], check=True)
        try:
            app = f"{folder}/TUFU DB Tools.app"
            subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
            text = subprocess.run(["codesign", "-dvv", app], capture_output=True, text=True, check=True).stderr
            arch = subprocess.run(["lipo", "-archs", f"{app}/Contents/MacOS/TUFU-DB-Tools"], capture_output=True, text=True, check=True).stdout.strip()
        finally:
            subprocess.run(["hdiutil", "detach", folder, "-quiet"], check=False)
    if arch != ("arm64" if "ARM64" in path.name else "x86_64"):
        raise SystemExit(f"{path.name} contains a program for {arch}.")
    if re.search(r"(?m)^Signature=adhoc$", text):
        return {"mode": "Ad-hoc", "signer": "", "thumbprint": "", "timestamp": False}
    if m := re.search(r"(?m)^Authority=(Developer ID Application: .+)$", text):
        return {"mode": "Developer ID", "signer": m.group(1), "thumbprint": "", "timestamp": "Timestamp=" in text}
    raise SystemExit(f"{path.name}: unknown signature")


def inspect(path: Path) -> dict:
    wanted = "darwin" if path.suffix == ".dmg" else "win32"
    if sys.platform != wanted:
        raise SystemExit(f"{path.name}: no verified entry in {METADATA}, and its signature can only be read on {'a Mac' if wanted == 'darwin' else 'Windows'}.")
    return inspect_mac(path) if wanted == "darwin" else inspect_windows(path)


def describe(path: Path, version: str, signing: dict) -> dict:
    end = path.name.removeprefix(f"TUFU-DB-Tools-{version}-")
    tested = json.loads((ROOT / "website" / "platforms.json").read_text(encoding="utf-8"))["tested"].get(version, {}).get(end, "")
    return {"filename": path.name, "version": version, "platform": "macOS" if end.startswith("macOS") else "Windows", "architecture": "arm64" if "ARM64" in end else "x64",
            "size": path.stat().st_size, "sha256": sha(path), "signing": signing, "tested": tested or "No record"}


def read_metadata(folder: Path, version: str) -> dict:
    """{file name: entry}. Every entry must belong to a file that is there, with the same size and checksum."""
    f = folder / METADATA
    if not f.is_file():
        return {}
    data, out = json.loads(f.read_text(encoding="utf-8")), {}
    for e in data["artifacts"]:
        p = folder / e["filename"]
        if data["version"] != version or e["version"] != version or not p.is_file() or e["sha256"] != sha(p) or e["size"] != p.stat().st_size or e["signing"]["mode"] not in MODES:
            raise SystemExit(f"{METADATA}: the entry of {e['filename']} is wrong.")
        out[e["filename"]] = e
    return out


def write_metadata(folder: Path, version: str, expected: str, known: dict):
    entries = []
    for end in FILES:
        path = folder / f"TUFU-DB-Tools-{version}-{end}"
        if not path.is_file():
            continue
        e = describe(path, version, known[path.name]["signing"] if path.name in known else inspect(path))
        mode = e["signing"]["mode"]
        if mode not in (("Ad-hoc", "Developer ID") if e["platform"] == "macOS" else (expected,)):
            raise SystemExit(f"{path.name} is signed as '{mode}', but '{expected}' was expected. Nothing is described as signed that is not.")
        entries.append(e)
    text = json.dumps({"version": version, "artifacts": entries}, indent=1, ensure_ascii=False)
    (folder / METADATA).write_text(text + "\n", encoding="utf-8", newline="\n")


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
    return read_metadata(folder, version)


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
    a.add_argument("--signing", choices=SIGNED, required=True, help="what the Windows files must be; a different signature stops the script")
    a.add_argument("--add", type=Path, action="append", default=[])
    a = a.parse_args()
    known = {}
    for source in a.add:
        known.update(check(source, a.version))
        for f in source.iterdir():
            if f.name in ("SHA256SUMS.txt", "RELEASE_NOTES.md", METADATA):
                continue
            if (a.folder / f.name).exists():
                raise SystemExit(f"{f.name} is already in {a.folder}. Nothing was replaced.")
            shutil.copyfile(f, a.folder / f.name)
    if not any((a.folder / f"TUFU-DB-Tools-{a.version}-{end}").is_file() for end in FILES):
        raise SystemExit(f"{a.folder} has no program of {a.version}.")
    write_metadata(a.folder, a.version, a.signing, known)
    (a.folder / "RELEASE_NOTES.md").write_text(notes(a.folder, a.version, a.signing), encoding="utf-8", newline="\n")
    write_sums(a.folder)
    check(a.folder, a.version)
    print(f"{len(sums(a.folder))} files with checksums in {a.folder}. Nothing was published.")


if __name__ == "__main__":
    sys.exit(main())
