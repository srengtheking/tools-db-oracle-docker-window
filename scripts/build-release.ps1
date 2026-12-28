<#
Builds, signs, checks and collects a release in release\v<version>. Stops at the first problem. Publishes nothing.

  .\scripts\build-release.ps1 -Version "2.0.0" -SigningMode Development

-SigningMode None         unsigned files; the release notes say so
-SkipInstallers           only the portable EXE, for a computer without Inno Setup and WiX
-SkipBuild                uses what build.bat left in dist (for repeated tests)
#>
param(
    [Parameter(Mandatory)][string]$Version,
    [ValidateSet("Development", "Production", "None")][string]$SigningMode = "Development",
    [string]$Thumbprint,
    [switch]$SkipInstallers, [switch]$SkipBuild
)
. "$PSScriptRoot\common.ps1"
$app = Get-AppVersion
if ($Version -ne $app) { throw "app\__init__.py says $app, not $Version. Change the version there: every other place reads it from it." }
$null = Get-NumericVersion $Version
$release = Join-Path $Root "release\v$Version"
if ((Test-Path -LiteralPath $release) -and (Get-ChildItem -LiteralPath $release -Force)) { throw "$release is not empty. Move or delete it first." }
$changed = git -C $Root status --porcelain
if ($changed) { Write-Warning "There are changes that are not committed. A release should be built from a commit." }

if (-not $SkipBuild) {
    Push-Location $Root
    try { & "$Root\build.bat" nopause | Out-Host; if ($LASTEXITCODE -ne 0) { throw "build.bat failed." } } finally { Pop-Location }
}
$null = New-Item -ItemType Directory -Force $release
$stage = Join-Path ([IO.Path]::GetTempPath()) "tufu-release-$([guid]::NewGuid().ToString('N'))"
try {
    # Copies: dist stays as build.bat made it
    Copy-Item -LiteralPath "$Root\dist\TUFU-DB-Tools" -Destination $stage -Recurse
    $portable = Join-Path $release "TUFU-DB-Tools-v$Version-Portable-x64.exe"
    Copy-Item -LiteralPath "$Root\dist\TUFU-DB-Tools.exe" -Destination $portable
    $built = (Get-Item $portable).VersionInfo.ProductVersion
    if ($built -ne $Version) { throw "The EXE in dist has the version $built. Build again." }
    $sign = { param($files) if ($SigningMode -ne "None") { & "$PSScriptRoot\sign-release.ps1" -Path $files -Mode $SigningMode -Thumbprint $Thumbprint | Format-Table | Out-Host } }
    if ($SigningMode -eq "Development") { & "$PSScriptRoot\create-dev-certificate.ps1" -PublicCertificate (Join-Path $release "TUFU-DEV-Public.cer") | Format-List | Out-Host }
    & $sign @($portable, (Join-Path $stage "TUFU-DB-Tools.exe"))
    if (-not $SkipInstallers) {
        $setup = & "$PSScriptRoot\build-installer.ps1" -Source $stage -Output $release
        $msi = & "$PSScriptRoot\build-msi.ps1" -Source $stage -Output $release
        & $sign @($setup.FullName, $msi.FullName)
    }
}
finally { if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -Confirm:$false } }

$log = (Get-Content -Raw -Encoding UTF8 -LiteralPath "$Root\CHANGELOG.md") -replace "`r", ""
$part = [regex]::Match($log, "(?ms)^## $([regex]::Escape($Version))[^\n]*\n(.*?)(?=^## |\z)").Groups[1].Value.Trim()
if (-not $part) { throw "CHANGELOG.md has no section for $Version." }
$signed = switch ($SigningMode) {
    "Development" { "The files are signed with the self-signed certificate ``CN=TUFU-DEV``. It is **not publicly trusted**: Windows shows *unknown publisher*. The signature and ``SHA256SUMS.txt`` only let you check that a file was not changed." }
    "Production" { "The files are signed with a certificate from a public authority and have a time stamp." }
    "None" { "**The files are not signed.** Check them with ``SHA256SUMS.txt``." }
}
$utf8 = New-Object Text.UTF8Encoding $false
$fence = '```'
$notes = "# TUFU DB Tools v$Version`n`n$part`n`n## Signature`n`n$signed`n`n## Check a download`n`n${fence}powershell`nGet-FileHash .\TUFU-DB-Tools-v$Version-Portable-x64.exe`n${fence}`n"
[IO.File]::WriteAllText((Join-Path $release "RELEASE_NOTES.md"), $notes, $utf8)
$sums = Get-ChildItem -LiteralPath $release -File | Where-Object Name -ne "SHA256SUMS.txt" | Sort-Object Name | ForEach-Object { "$((Get-FileHash -LiteralPath $_.FullName).Hash.ToLower())  $($_.Name)" }
[IO.File]::WriteAllText((Join-Path $release "SHA256SUMS.txt"), ($sums -join "`n") + "`n", $utf8)
& "$PSScriptRoot\test-release.ps1" -Version $Version -SigningMode $SigningMode -SkipInstallers:$SkipInstallers
Get-ChildItem -LiteralPath $release | Select-Object Name, @{ n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } } | Format-Table | Out-Host
Write-Host "Nothing was published."
