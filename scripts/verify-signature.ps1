<#
Checks that files are signed, unchanged and signed by the expected certificate. Fails otherwise.
Development: Windows does not trust a self-signed certificate, and this script says so. It is not a public signature.
#>
param(
    [Parameter(Mandatory)][string[]]$Path,
    [ValidateSet("Development", "Production")][string]$Mode = "Development",
    [string]$Thumbprint
)
. "$PSScriptRoot\common.ps1"
foreach ($file in $Path) {
    $s = Get-AuthenticodeSignature -LiteralPath $file
    $name = Split-Path $file -Leaf
    if (-not $s.SignerCertificate) { throw "$name is not signed." }
    if ($s.Status -eq "HashMismatch") { throw "$name was changed after it was signed." }
    if ($Thumbprint -and $s.SignerCertificate.Thumbprint -ne $Thumbprint) { throw "$name is signed by another certificate: $($s.SignerCertificate.Thumbprint)" }
    if ($Mode -eq "Production") {
        if ($s.Status -ne "Valid") { throw "${name}: Windows does not trust the signature: $($s.StatusMessage)" }
        if (-not $s.TimeStamperCertificate) { throw "$name has no time stamp." }
    }
    # UnknownError here only means "root not trusted"; anything else is a real problem
    elseif ($s.Status -notin "Valid", "UnknownError", "NotTrusted" -or $s.SignerCertificate.Subject -ne $Subject) { throw "${name}: $($s.Status) $($s.StatusMessage)" }
    [pscustomobject]@{ File = $name; Signer = $s.SignerCertificate.Subject; Thumbprint = $s.SignerCertificate.Thumbprint
                       TrustedHere = $s.Status -eq "Valid"; TimeStamp = [bool]$s.TimeStamperCertificate }
}
