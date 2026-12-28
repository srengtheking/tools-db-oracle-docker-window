<#
Signs files with SHA-256 and checks them. Stops at the first problem.

  -Mode Development   the self-signed CN=TUFU-DEV certificate of create-dev-certificate.ps1
  -Mode Production    a certificate from a public authority: -Thumbprint. A time stamp is required
In both modes GitHub Actions can give the certificate in CODE_SIGN_CERT_BASE64 and CODE_SIGN_CERT_PASSWORD.
#>
param(
    [Parameter(Mandatory)][string[]]$Path,
    [ValidateSet("Development", "Production")][string]$Mode = "Development",
    [string]$Thumbprint,
    [string]$TimestampServer = "http://timestamp.digicert.com"
)
. "$PSScriptRoot\common.ps1"
$cert = Get-SigningCertificate $Mode $Thumbprint
try {
    foreach ($file in $Path) {
        $file = (Resolve-Path -LiteralPath $file).ProviderPath
        $a = @{ LiteralPath = $file; Certificate = $cert; HashAlgorithm = "SHA256"; IncludeChain = "NotRoot" }
        if ($Mode -eq "Production") { $a.TimestampServer = $TimestampServer }
        $null = Set-AuthenticodeSignature @a
        & "$PSScriptRoot\verify-signature.ps1" -Path $file -Mode $Mode -Thumbprint $cert.Thumbprint
    }
}
finally { if ($env:CODE_SIGN_CERT_BASE64 -and -not $Thumbprint) { $cert.Reset() } }
