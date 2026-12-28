# Shared by the release scripts. Dot-source it: . "$PSScriptRoot\common.ps1"
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 3
$Root = Split-Path $PSScriptRoot
$Subject = "CN=TUFU-DEV"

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

function Get-DevCertificate {
    Get-ChildItem Cert:\CurrentUser\My | Where-Object {
        $_.Subject -eq $Subject -and $_.HasPrivateKey -and $_.NotAfter -gt (Get-Date).AddDays(30) -and
        ($_.EnhancedKeyUsageList | Where-Object { $_.ObjectId -eq "1.3.6.1.5.5.7.3.3" })
    } | Sort-Object NotAfter -Descending | Select-Object -First 1
}
