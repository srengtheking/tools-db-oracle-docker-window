<# Builds the MSI with WiX Toolset 3.14 from the folder version of the program. #>
param([string]$Source = (Join-Path (Split-Path $PSScriptRoot) "dist\TUFU-DB-Tools"), [string]$Output = (Join-Path (Split-Path $PSScriptRoot) "release"))
. "$PSScriptRoot\common.ps1"
$version, $help = (Get-AppVersion), "Install WiX Toolset 3.14.1: winget install --id WiXToolset.WiXToolset --version 3.14.1.8722"
$places = @("${env:ProgramFiles(x86)}\WiX Toolset v3.*\bin")
if (Test-Path Env:\WIX) { $places += (Join-Path $env:WIX "bin") }
$heat, $candle, $light = "heat.exe", "candle.exe", "light.exe" | ForEach-Object { $n = $_; Find-Tool $n ($places | ForEach-Object { Join-Path $_ $n }) $help }
if (-not (Test-Path -LiteralPath (Join-Path $Source "TUFU-DB-Tools.exe"))) { throw "Run build.bat first: $Source has no program." }
$null = New-Item -ItemType Directory -Force $Output
$Source, $Output = (Resolve-Path $Source).ProviderPath, (Resolve-Path $Output).ProviderPath
$work = Join-Path ([IO.Path]::GetTempPath()) "tufu-msi-$([guid]::NewGuid().ToString('N'))"
$null = New-Item -ItemType Directory $work
try {
    Invoke-Tool $heat @("dir", $Source, "-nologo", "-cg", "ProgramFiles", "-dr", "INSTALLDIR", "-ag", "-srd", "-sfrag", "-scom", "-sreg", "-platform", "x64", "-var", "var.Source", "-out", "$work\files.wxs")
    $numeric = Get-NumericVersion $version
    Invoke-Tool $candle @("-nologo", "-arch", "x64", "-dVersion=$numeric", "-dFullVersion=$version", "-dSource=$Source", "-dRoot=$Root", "-out", "$work\", "$work\files.wxs", (Join-Path $Root "installer\TUFU-DB-Tools.wxs"))
    $msi = Join-Path $Output "TUFU-DB-Tools-$version-Windows-x64.msi"
    # ICE38, 43, 57, 64, 90, 91: rules for packages that are only per user or only for all users. This one supports both
    # ICE61: warns that the same version may be replaced, which is wanted
    Invoke-Tool $light @("-nologo", "-ext", "WixUIExtension", "-cultures:en-us", "-sice:ICE38", "-sice:ICE43", "-sice:ICE57", "-sice:ICE61", "-sice:ICE64", "-sice:ICE90", "-sice:ICE91", "-spdb", "-out", $msi, "$work\files.wixobj", "$work\TUFU-DB-Tools.wixobj")
    Get-Item -LiteralPath $msi
}
finally { Remove-Item -LiteralPath $work -Recurse -Force -Confirm:$false }
