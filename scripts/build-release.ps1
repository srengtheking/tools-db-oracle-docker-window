<#
Builds, signs, checks and collects a release in release\v<version>. Stops at the first problem. Publishes nothing.

  .\scripts\build-release.ps1 -Version "2.0.0" -SigningMode Development

-SigningMode None         unsigned files; the release notes say so
-MacFiles FOLDER          adds the DMGs of the release workflow (artifact "macos"), after checking their SHA256SUMS.txt
-SkipInstallers           only the portable EXE, for a computer without Inno Setup and WiX
-SkipBuild                uses what build.bat left in dist (for repeated tests)
#>
param(
    [Parameter(Mandatory)][string]$Version,
    [ValidateSet("Development", "Production", "None")][string]$SigningMode = "Development",
    [string]$Thumbprint, [string[]]$MacFiles,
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
    $portable = Join-Path $release "TUFU-DB-Tools-$Version-Windows-x64-Portable.exe"
    Copy-Item -LiteralPath "$Root\dist\TUFU-DB-Tools.exe" -Destination $portable
    $built = (Get-Item $portable).VersionInfo.ProductVersion
    if ($built -ne $Version) { throw "The EXE in dist has the version $built. Build again." }
    $sign = { param($files) if ($SigningMode -ne "None") { & "$PSScriptRoot\sign-release.ps1" -Path $files -Mode $SigningMode -Thumbprint $Thumbprint | Format-Table | Out-Host } }
    if ($SigningMode -eq "Development") { & "$PSScriptRoot\create-dev-certificate.ps1" -PublicCertificate (Join-Path $release "TUFU-DB-Tools-CodeSigning.cer") | Format-List | Out-Host }
    & $sign @($portable, (Join-Path $stage "TUFU-DB-Tools.exe"))
    if (-not $SkipInstallers) {
        $setup = & "$PSScriptRoot\build-installer.ps1" -Source $stage -Output $release
        $msi = & "$PSScriptRoot\build-msi.ps1" -Source $stage -Output $release
        & $sign @($setup.FullName, $msi.FullName)
    }
}
finally { if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -Confirm:$false } }

$more = @($MacFiles | Where-Object { $_ } | ForEach-Object { "--add"; $_ })
Invoke-Tool "python" (@("$PSScriptRoot\collect-release.py", $Version, $release, "--signing", $SigningMode) + $more)
& "$PSScriptRoot\test-release.ps1" -Version $Version -SigningMode $SigningMode -SkipInstallers:$SkipInstallers
Get-ChildItem -LiteralPath $release | Select-Object Name, @{ n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } } | Format-Table | Out-Host
Write-Host "Nothing was published."
