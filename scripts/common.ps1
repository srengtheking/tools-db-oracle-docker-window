# Shared by the release scripts. Dot-source it: . "$PSScriptRoot\common.ps1"
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 3
$Root = Split-Path $PSScriptRoot
$Subject = "CN=TUFU-DEV"
# Public fingerprint of the certificate that signs the published files. Users compare it, so change it only on purpose, together with guide\en\signatures.md
$ReleaseThumbprint = "7116DD95A7A09C374638D43F6808904E2D48C738"

function Get-AppVersion {
    $m = [regex]::Match((Get-Content -Raw -LiteralPath (Join-Path $Root "app\__init__.py")), '__version__ = "([^"]+)"')
    if (-not $m.Success) { throw "No version in app\__init__.py" }
    $m.Groups[1].Value
}

function Get-NumericVersion([string]$Version) {
    if ($Version -notmatch '^(\d+\.\d+\.\d+)(-[0-9A-Za-z.]+)?$') { throw "'$Version' is not a version such as 2.0.0 or 2.0.0-beta.1" }
    $Matches[1]
}

function Find-Tool([string]$Name, [string[]]$Places, [string]$Help) {
    $found = Get-Command $Name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { return $found.Source }
    foreach ($p in $Places) {
        $hit = Get-Item -Path $p -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    if ($Help) { throw "$Name was not found. $Help" }
}

function Invoke-Tool([string]$Tool, [string[]]$Arguments) {
    & $Tool @Arguments | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $Tool -Leaf) failed with exit code $LASTEXITCODE" }
}

# The certificate for a signing mode. The variables CODE_SIGN_CERT_BASE64 and CODE_SIGN_CERT_PASSWORD (GitHub Actions) come first;
# such a certificate stays in memory and never becomes a file.
function Get-SigningCertificate([ValidateSet("Development", "Production")][string]$Mode, [string]$Thumbprint, [switch]$Optional) {
    if ($Mode -eq "Production" -and $Thumbprint) { $cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$Thumbprint" }
    elseif ($env:CODE_SIGN_CERT_BASE64) {
        $cert = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList @(
            [Convert]::FromBase64String($env:CODE_SIGN_CERT_BASE64), $env:CODE_SIGN_CERT_PASSWORD, [Security.Cryptography.X509Certificates.X509KeyStorageFlags]::DefaultKeySet)
        if ($Mode -eq "Development" -and $cert.Thumbprint -ne $ReleaseThumbprint) { throw "The imported certificate is not the published one ($ReleaseThumbprint)." }
    }
    elseif ($Mode -eq "Production") { throw "Production signing needs -Thumbprint, or CODE_SIGN_CERT_BASE64 and CODE_SIGN_CERT_PASSWORD." }
    else {
        $cert = Get-ChildItem Cert:\CurrentUser\My | Where-Object {
            $_.Subject -eq $Subject -and $_.HasPrivateKey -and $_.NotAfter -gt (Get-Date).AddDays(30) -and
            ($_.EnhancedKeyUsageList | Where-Object { $_.ObjectId -eq "1.3.6.1.5.5.7.3.3" })
        } | Sort-Object @{ e = { $_.Thumbprint -eq $ReleaseThumbprint } }, NotAfter -Descending | Select-Object -First 1
        if (-not $cert -and -not $Optional) { throw "There is no development certificate. Run scripts\create-dev-certificate.ps1 first." }
        if ($cert -and $cert.Thumbprint -ne $ReleaseThumbprint) { Write-Warning "This is not the published certificate ($ReleaseThumbprint). Do not publish files signed with it." }
    }
    if ($cert -and $Mode -eq "Production" -and $cert.Subject -eq $cert.Issuer) { throw "A self-signed certificate cannot be used for Production signing." }
    $cert
}
