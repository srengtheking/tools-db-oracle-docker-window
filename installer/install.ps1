<#
Optional per-user installation. No administrator rights are needed.

  powershell -ExecutionPolicy Bypass -File installer\install.ps1              install, with shortcuts
  powershell -ExecutionPolicy Bypass -File installer\install.ps1 -Uninstall   remove program and shortcuts

Uninstall keeps your settings, logs, saved passwords, schedules, backups and all Docker data.
#>
param(
    [switch]$Uninstall,
    [string]$Target = (Join-Path $env:LOCALAPPDATA "Programs\TUFU DB Tools"),
    [string[]]$ShortcutFolders = @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))
)
$ErrorActionPreference = "Stop"
$exe = Join-Path $Target "TUFU-DB-Tools.exe"
$links = $ShortcutFolders | ForEach-Object { Join-Path $_ "TUFU DB Tools.lnk" }

if ($Uninstall) {
    $parts = Join-Path $Target "_internal"   # program files copied by this script
    if ((Test-Path -LiteralPath $exe) -and (Test-Path -LiteralPath $parts)) { Remove-Item -LiteralPath $parts -Recurse -Confirm:$false }
    foreach ($file in @($links) + $exe) { if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Confirm:$false } }
    # Only an empty folder is removed
    if ((Test-Path -LiteralPath $Target) -and -not (Get-ChildItem -LiteralPath $Target -Force)) { Remove-Item -LiteralPath $Target -Confirm:$false }
    Write-Output "Removed. Settings and logs are kept in $env:LOCALAPPDATA\TUFU-DEV\TUFU DB Tools"
    Write-Output "Scheduled backups are kept in Task Scheduler (folder TUFU-DEV) and will fail without the program: delete them there."
    exit 0
}

$source = Join-Path (Split-Path $PSScriptRoot) "dist\TUFU-DB-Tools"
if (-not (Test-Path -LiteralPath $source)) { $source = Join-Path $PSScriptRoot "TUFU-DB-Tools" }
if (-not (Test-Path -LiteralPath $source)) { throw "The program folder TUFU-DB-Tools was not found. Run build.bat first." }
New-Item -ItemType Directory -Force $Target | Out-Null
Copy-Item -Path (Join-Path $source "*") -Destination $Target -Recurse -Force
$shell = New-Object -ComObject WScript.Shell
foreach ($link in $links) {
    $s = $shell.CreateShortcut($link)
    $s.TargetPath, $s.WorkingDirectory, $s.Description = $exe, $Target, "Oracle Management Studio"
    $s.Save()
}
Write-Output "Installed: $exe"
