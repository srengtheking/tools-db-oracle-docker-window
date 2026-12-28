<# Builds the Setup EXE with Inno Setup 6 from the folder version of the program. #>
param([string]$Source = (Join-Path (Split-Path $PSScriptRoot) "dist\TUFU-DB-Tools"), [string]$Output = (Join-Path (Split-Path $PSScriptRoot) "release"))
. "$PSScriptRoot\common.ps1"
$version = Get-AppVersion
$iscc = Find-Tool "ISCC.exe" @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") `
    "Install Inno Setup 6.7.3: winget install --id JRSoftware.InnoSetup --version 6.7.3"
if (-not (Test-Path -LiteralPath (Join-Path $Source "TUFU-DB-Tools.exe"))) { throw "Run build.bat first: $Source has no program." }
$null = New-Item -ItemType Directory -Force $Output
Invoke-Tool $iscc @("/Qp", "/DAppVersion=$version", "/DNumericVersion=$(Get-NumericVersion $version)", "/DSource=$((Resolve-Path $Source).ProviderPath)",
    "/DOutput=$((Resolve-Path $Output).ProviderPath)", (Join-Path $Root "installer\TUFU-DB-Tools.iss"))
Get-Item -LiteralPath (Join-Path $Output "TUFU-DB-Tools-$version-Windows-x64-Setup.exe")
