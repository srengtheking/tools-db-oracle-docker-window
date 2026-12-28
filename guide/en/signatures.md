---
title: Signatures and checksums
summary: What the warnings of Windows and macOS mean, and how to check that a download is genuine.
category: start
order: 5
related: install-windows,install-macos
keywords: smartscreen unknown publisher certificate sha256 hash verify gatekeeper self-signed ad-hoc notarized
---
## Why there is a warning

Windows and macOS trust programs whose makers pay for a certificate or a membership. TUFU DB Tools is free and does not have one.

- **Windows files** are signed with the project's own certificate, `CN=TUFU-DEV`. The signature shows whether a file was changed after signing. Microsoft has not checked who made it, so Windows says *unknown publisher*.
- **Mac files** have an *ad-hoc* signature. It shows damage, but not who made the program. They are not notarized by Apple.

## Check a download

The checksum is the important check. Compare the result with the line of the same file in `SHA256SUMS.txt`.

::: windows
```powershell
Get-FileHash .\TUFU-DB-Tools-2.0.0-Windows-x64-Setup.exe
```

To see the signature too:

```powershell
Get-AuthenticodeSignature .\TUFU-DB-Tools-2.0.0-Windows-x64-Setup.exe | Format-List Status, SignerCertificate
```

The thumbprint must be `7116DD95A7A09C374638D43F6808904E2D48C738`. The status `UnknownError` with the text *root certificate which is not trusted* is normal here. `HashMismatch` is not: delete that file.
:::

::: macos
```bash
shasum -a 256 TUFU-DB-Tools-2.0.0-macOS-ARM64.dmg
```
:::

If the numbers differ, delete the file and download it again.

> [!WARNING] A checksum from the same page protects against a damaged download, not against a hacked page. If you got the file from a friend, ask them to read you the checksum over the phone or in a chat.

## The public certificate

A release also has `TUFU-DB-Tools-CodeSigning.cer`. You do not need to install it. Installing it would make Windows trust everything that is signed with it, so do that only if you understand and want that.
