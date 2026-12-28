# Code signing

Windows files. For macOS see [BUILD_MACOS.md](BUILD_MACOS.md): ad-hoc signature, no paid membership.

| Mode | Certificate | What Windows says |
|---|---|---|
| Development | Self-signed `CN=TUFU-DEV`, RSA 3072, SHA-256, valid 5 years | **Unknown publisher.** SmartScreen can warn |
| Production | From a public certificate authority, with a time stamp | Your verified name |
| None | None | Unknown publisher |

A self-signed certificate is **not** publicly trusted. It proves only that two files come from the same key and were not changed. No script and no installer adds it to the trusted certificates of a computer.

## Development

```powershell
powershell -ExecutionPolicy Bypass -File scripts\create-dev-certificate.ps1
```

Creates the certificate once in *Current User > Personal* and uses it again for later releases. The private key cannot be exported (unless you choose `-Exportable`) and is never written to a file. A release contains only `TUFU-DB-Tools-CodeSigning.cer`, which has no private key.

The published files use the certificate with the thumbprint `7116DD95A7A09C374638D43F6808904E2D48C738`. It is written in `scripts/common.ps1` and in the User Guide, so that users can compare it. Signing with another one gives a warning.

If you lose the key, for example with a new computer, create a new certificate; its thumbprint changes in both places. To trust it on your own test computer, import the `.cer` yourself under *Trusted Root* and *Trusted Publishers*. Do not ask users to do that.

### On GitHub

Not possible with the present key, on purpose: it cannot leave this computer. The release workflow then builds and tests the Windows files, but its draft contains only the Mac files; you add the signed Windows files from your computer ([RELEASE_PROCESS.md](RELEASE_PROCESS.md)).

If you prefer that GitHub signs, make a new certificate with `-Exportable`, change the thumbprint in both places, and put it into the secrets `DEV_SIGN_CERT_BASE64` and `DEV_SIGN_CERT_PASSWORD` of the environment `release`. Everybody who can change that environment can then sign as TUFU-DEV. A certificate with another thumbprint is refused.

## Production

Locally with a certificate in your Windows store, or on a hardware token:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\sign-release.ps1 -Path <file> -Mode Production -Thumbprint <thumbprint>
```

On GitHub: secrets `CODE_SIGN_CERT_BASE64` (the PFX as Base64) and `CODE_SIGN_CERT_PASSWORD` **in the environment `release`**, not in the repository, so pull requests can never read them. The certificate is loaded in memory only. Most authorities now give out keys only on hardware or in a cloud service; those need their own signing tool instead of these secrets.

## Order

Program files are signed first, then the installers are built from the signed files, then the installers are signed. Every signature is checked at once (`verify-signature.ps1`), and the first problem stops the release. `release-metadata.json` and `SHA256SUMS.txt` are made last, from the signatures that are really in the files.

`.gitignore` and `scripts/check_secrets.py` keep keys and certificates out of Git.
