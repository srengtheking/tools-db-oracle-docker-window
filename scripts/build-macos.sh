#!/bin/bash
# Build "TUFU DB Tools.app" and the DMG for the processor of this Mac. Publishes nothing.
#
#   bash scripts/build-macos.sh              packages, tests, program, DMG, checks
#   SKIP_TESTS=1 bash scripts/build-macos.sh  when the tests have just run
#
# Result: release/macos/TUFU-DB-Tools-<version>-macOS-ARM64.dmg or ...-macOS-Intel.dmg, and SHA256SUMS.txt
# The signature is ad-hoc: no Apple membership, no Developer ID, not notarized. See docs/BUILD_MACOS.md
set -euo pipefail
cd "$(dirname "$0")/.."

[ "$(uname -s)" = Darwin ] || { echo "This script runs only on macOS." >&2; exit 1; }
[ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = 0 ] || { echo "This terminal runs under Rosetta. Open one without Rosetta." >&2; exit 1; }
case "$(uname -m)" in
  arm64)  kind=ARM64; export MACOSX_DEPLOYMENT_TARGET=14.0 ;;
  x86_64) kind=Intel; export MACOSX_DEPLOYMENT_TARGET=15.0 ;;
  *) echo "Unknown processor: $(uname -m)" >&2; exit 1 ;;
esac
python=${PYTHON:-python3}
"$python" -c 'import sys; sys.exit(sys.version_info < (3, 15))' || { echo "Python 3.15 is needed (python.org). Set PYTHON to its path." >&2; exit 1; }
[ "$("$python" -c 'import platform; print(platform.machine())')" = "$(uname -m)" ] || { echo "This Python is for another processor." >&2; exit 1; }

echo "== Packages"
if [ -z "${VIRTUAL_ENV:-}" ] && [ -z "${CI:-}" ]; then
  # An own environment: the Python of the system stays as it is
  "$python" -m venv build/venv-macos
  python=build/venv-macos/bin/python
fi
if [ "$kind" = Intel ] && ! "$python" -c 'import cryptography' 2>/dev/null; then
  command -v brew >/dev/null && command -v cargo >/dev/null || { echo "Intel Macs need Homebrew (openssl@3) and Rust to compile cryptography." >&2; exit 1; }
  OPENSSL_DIR="$(brew --prefix openssl@3)" OPENSSL_STATIC=1 "$python" -m pip install --disable-pip-version-check -q --no-binary cryptography "$(grep '^cryptography==' requirements-lock-macos.txt)"
fi
"$python" -m pip install --disable-pip-version-check -q -r requirements-lock-macos.txt

if [ -z "${SKIP_TESTS:-}" ]; then
  echo "== Tests"
  QT_QPA_PLATFORM=offscreen "$python" -m unittest discover -s tests
fi

echo "== Program"
version=$("$python" -c 'import app; print(app.__version__)')
"$python" -m PyInstaller --noconfirm --clean --log-level WARN build/TUFU-DB-Tools.spec
app="dist/TUFU DB Tools.app"
codesign --verify --deep --strict "$app"
codesign -dv "$app" 2>&1 | grep -q '^Signature=adhoc' || { echo "The signature is not the expected ad-hoc signature." >&2; exit 1; }
[ "$(/usr/libexec/PlistBuddy -c 'Print TUFUVersion' "$app/Contents/Info.plist")" = "$version" ] || { echo "Wrong version in Info.plist" >&2; exit 1; }
[ "$(lipo -archs "$app/Contents/MacOS/TUFU-DB-Tools")" = "$(uname -m)" ] || { echo "The program is for another processor." >&2; exit 1; }

echo "== DMG"
out=release/macos
dmg="$out/TUFU-DB-Tools-$version-macOS-$kind.dmg"
mkdir -p "$out"
[ ! -e "$dmg" ] || { echo "$dmg exists already. Move it away first." >&2; exit 1; }
work=$(mktemp -d "${TMPDIR:-/tmp}/tufu-dmg.XXXXXX")
mount=""
cleanup() {
  [ -z "$mount" ] || hdiutil detach "$mount" -quiet || hdiutil detach "$mount" -force -quiet || true
  rm -rf "$work"            # made by mktemp above
}
trap cleanup EXIT
mkdir "$work/files" "$work/data"
ditto "$app" "$work/files/TUFU DB Tools.app"
ln -s /Applications "$work/files/Applications"
for try in 1 2 3; do        # hdiutil sometimes says "Resource busy"
  hdiutil create -quiet -volname "TUFU DB Tools" -srcfolder "$work/files" -fs HFS+ -format UDZO "$dmg" && break
  rm -f "$dmg"; [ "$try" -lt 3 ] || { echo "The DMG could not be made." >&2; exit 1; }
  sleep 5
done

echo "== Check the DMG as a user gets it"
hdiutil verify -quiet "$dmg"
mkdir "$work/mount"
hdiutil attach "$dmg" -quiet -readonly -nobrowse -noautoopen -mountpoint "$work/mount"
mount="$work/mount"
[ "$(readlink "$mount/Applications")" = /Applications ]
codesign --verify --deep --strict "$mount/TUFU DB Tools.app"
# Own data folder and passwords in memory: personal settings are never read
TUFU_DATA_DIR="$work/data" TUFU_MEMORY_CREDENTIALS=1 "$mount/TUFU DB Tools.app/Contents/MacOS/TUFU-DB-Tools" --self-test "$work/data/report.txt" || { cat "$work/data/report.txt"; exit 1; }
grep -q '^PASS' "$work/data/report.txt" || { cat "$work/data/report.txt"; exit 1; }
echo "ok   $(grep -c '^ok ' "$work/data/report.txt") checks inside the program"

hdiutil detach "$mount" -quiet && mount=""
# Reads the signature from the DMG again and writes release-metadata.json, notes and checksums
"$python" scripts/collect-release.py "$version" "$out" --signing None
echo "Done: $dmg ($(du -h "$dmg" | cut -f1 | tr -d ' ')). Ad-hoc signature, not notarized. Nothing was published."
