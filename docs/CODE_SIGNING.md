# Code signing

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

Creates the certificate once in *Current User > Personal* and uses it again for later releases. The private key cannot be exported (unless you choose `-Exportable`) and is never written to a file. A release contains only `TUFU-DEV-Public.cer`, which has no private key.

If you lose the key, for example with a new computer, create a new certificate; its thumbprint changes. To trust it on your own test computer, import the `.cer` yourself under *Trusted Root* and *Trusted Publishers*. Do not ask users to do that.

## Production

Locally with a certificate in your Windows store, or on a hardware token:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\sign-release.ps1 -Path <file> -Mode Production -Thumbprint <thumbprint>
```

On GitHub: secrets `CODE_SIGN_CERT_BASE64` (the PFX as Base64) and `CODE_SIGN_CERT_PASSWORD` **in the environment `release`**, not in the repository, so pull requests can never read them. The certificate is loaded in memory only. Most authorities now give out keys only on hardware or in a cloud service; those need their own signing tool instead of these secrets.

## Order

Program files are signed first, then the installers are built from the signed files, then the installers are signed. Every signature is checked at once (`verify-signature.ps1`), and the first problem stops the release. `SHA256SUMS.txt` is made last.

`.gitignore` and `scripts/check_secrets.py` keep keys and certificates out of Git.
