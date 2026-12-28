<#
Signs files with SHA-256 and checks them. Stops at the first problem.

  -Mode Development   the self-signed CN=TUFU-DEV certificate of create-dev-certificate.ps1
  -Mode Production    a certificate from a public authority: -Thumbprint, or the variables CODE_SIGN_CERT_BASE64 and
                      CODE_SIGN_CERT_PASSWORD (GitHub Actions). A time stamp is required
#>
param(
    [Parameter(Mandatory)][string[]]$Path,
    [ValidateSet("Development", "Production")][string]$Mode = "Development",
    [string]$Thumbprint,
    [string]$TimestampServer = "http://timestamp.digicert.com"
)
. "$PSScriptRoot\common.ps1"
$imported = $null
try {
    if ($Mode -eq "Development") {
        $cert = Get-DevCertificate
        if (-not $cert) { throw "There is no development certificate. Run scripts\create-dev-certificate.ps1 first." }
    }
    elseif ($Thumbprint) { $cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint" }
    elseif ($env:CODE_SIGN_CERT_BASE64) {
        # Only in memory: the certificate never becomes a file
        $cert = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList @(
            [Convert]::FromBase64String($env:CODE_SIGN_CERT_BASE64), $env:CODE_SIGN_CERT_PASSWORD, [Security.Cryptography.X509Certificates.X509KeyStorageFlags]::DefaultKeySet)
        $imported = $cert
    }
    else { throw "Production signing needs -Thumbprint, or CODE_SIGN_CERT_BASE64 and CODE_SIGN_CERT_PASSWORD." }
    if ($Mode -eq "Production" -and $cert.Subject -eq $cert.Issuer) { throw "A self-signed certificate cannot be used for Production signing." }

    foreach ($file in $Path) {
        $file = (Resolve-Path -LiteralPath $file).ProviderPath
        $a = @{ LiteralPath = $file; Certificate = $cert; HashAlgorithm = "SHA256"; IncludeChain = "NotRoot" }
        if ($Mode -eq "Production") { $a.TimestampServer = $TimestampServer }
        $null = Set-AuthenticodeSignature @a
        & "$PSScriptRoot\verify-signature.ps1" -Path $file -Mode $Mode -Thumbprint $cert.Thumbprint
    }
}
finally { if ($imported) { $imported.Reset() } }
