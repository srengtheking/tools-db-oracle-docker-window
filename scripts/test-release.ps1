<#
Tests the files in release\v<version>: names, checksums, signatures, versions, and a hidden start of the program that opens every page.
-Install also installs, starts and removes both installers in a temporary folder. It stops when TUFU DB Tools is already installed, and
never touches settings, containers or databases. It makes two tasks without a start time, and removes them.
-AllUsers does that for all users of the computer. That needs an administrator prompt.
#>
param([Parameter(Mandatory)][string]$Version, [ValidateSet("Development", "Production", "None")][string]$SigningMode = "Development", [switch]$SkipInstallers, [switch]$Install, [switch]$AllUsers)
. "$PSScriptRoot\common.ps1"
$release = Join-Path $Root "release\v$Version"
$portable, $setup, $msi = "x64-Portable.exe", "x64-Setup.exe", "x64.msi" | ForEach-Object { Join-Path $release "TUFU-DB-Tools-$Version-Windows-$_" }
$programs = @($portable) + $(if (-not $SkipInstallers) { $setup, $msi })
foreach ($f in $programs + (Join-Path $release "RELEASE_NOTES.md")) { if (-not (Test-Path -LiteralPath $f)) { throw "Missing: $f" } }

$listed = @{}
foreach ($line in Get-Content -LiteralPath (Join-Path $release "SHA256SUMS.txt")) { $hash, $name = $line -split "  ", 2; $listed[$name] = $hash }
foreach ($f in Get-ChildItem -LiteralPath $release -File | Where-Object Name -ne "SHA256SUMS.txt") {
    if ($listed[$f.Name] -ne (Get-FileHash -LiteralPath $f.FullName).Hash.ToLower()) { throw "Wrong or missing checksum: $($f.Name)" }
    if ($f.Extension -in ".pfx", ".p12", ".key", ".pem", ".json", ".dmp" -and $f.Name -ne "release-metadata.json") { throw "$($f.Name) must not be in a release." }
}
Write-Host "ok   names and checksums ($($listed.Count) files)"
$meta = Get-Content -Raw -LiteralPath (Join-Path $release "release-metadata.json") | ConvertFrom-Json
foreach ($f in $programs) {
    $e = @($meta.artifacts | Where-Object filename -eq (Split-Path $f -Leaf))
    if ($e.Count -ne 1 -or $e[0].signing.mode -ne $SigningMode -or $e[0].version -ne $Version -or $e[0].sha256 -ne $listed[(Split-Path $f -Leaf)]) { throw "release-metadata.json is wrong about $(Split-Path $f -Leaf)" }
}
Write-Host "ok   metadata of $(@($meta.artifacts).Count) files"
if ($SigningMode -ne "None") { & "$PSScriptRoot\verify-signature.ps1" -Path $programs -Mode $SigningMode | Format-Table | Out-Host }

function Test-Program([string]$Exe, [string]$What) {
    # Own folder and passwords in memory: personal connections are never read
    $data = Join-Path ([IO.Path]::GetTempPath()) "tufu-check-$([guid]::NewGuid().ToString('N'))"
    $null = New-Item -ItemType Directory $data
    $env:TUFU_DATA_DIR, $env:TUFU_MEMORY_CREDENTIALS = $data, "1"
    try {
        $p = Start-Process -FilePath $Exe -ArgumentList "--self-test", "`"$data\report.txt`"" -PassThru
        $null = $p.Handle    # without this, Windows PowerShell does not know the exit code
        if (-not $p.WaitForExit(180000)) { $p.Kill(); throw "${What}: no answer after 3 minutes." }
        $report = Get-Content -Raw -LiteralPath "$data\report.txt"
        if ($p.ExitCode -ne 0 -or $report -notmatch "(?m)^PASS") { throw "$What failed:`n$report" }
        Write-Host "ok   $What ($(([regex]::Matches($report, '(?m)^ok ')).Count) checks)"
    }
    finally {
        Remove-Item Env:\TUFU_DATA_DIR, Env:\TUFU_MEMORY_CREDENTIALS -Confirm:$false
        Remove-Item -LiteralPath $data -Recurse -Force -Confirm:$false -ErrorAction SilentlyContinue
    }
}
Test-Program $portable "portable EXE starts and opens every page"

if ($Install -and -not $SkipInstallers) {
    if ($AllUsers -and -not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw "-AllUsers needs an administrator prompt." }
    $key = "HKCU:\Software\TUFU-DEV\TUFU DB Tools", "HKLM:\Software\TUFU-DEV\TUFU DB Tools"
    $present = @($key | Where-Object { Test-Path $_ }) + @("$env:LOCALAPPDATA\Programs\TUFU DB Tools", "$env:ProgramFiles\TUFU DB Tools" | Where-Object { Test-Path -LiteralPath $_ })
    if ($present) { throw "TUFU DB Tools is already installed ($($present -join ', ')). The installers are not tested on this computer." }
    $links = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs") | ForEach-Object { Join-Path $_ "TUFU DB Tools.lnk" })
    if ($links | Where-Object { Test-Path -LiteralPath $_ }) { throw "A shortcut 'TUFU DB Tools' already exists. The installers are not tested on this computer." }
    if ($AllUsers) {
        $links = @([Environment]::GetFolderPath("CommonDesktopDirectory"), [Environment]::GetFolderPath("CommonPrograms") | ForEach-Object { Join-Path $_ "TUFU DB Tools.lnk" })
        if ($links | Where-Object { Test-Path -LiteralPath $_ }) { throw "A shortcut 'TUFU DB Tools' already exists. The installers are not tested on this computer." }
    }
    $scope, $msiScope, $home_ = if ($AllUsers) { "/ALLUSERS", 'MSIINSTALLPERUSER=""', $key[1] } else { "/CURRENTUSER", "", $key[0] }
    # RUNNER_TEMP: the temporary folder of GitHub has a short name (RUNNER~1), and Windows compares names of programs
    $dir = Join-Path $(if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }) "tufu install $([guid]::NewGuid().ToString('N'))"
    function Run-Quiet([string]$File, [string]$Arguments, [string]$What) {
        $p = Start-Process -FilePath $File -ArgumentList $Arguments -PassThru
        $null = $p.Handle
        if (-not $p.WaitForExit(300000)) { throw "${What}: still running after 5 minutes." }
        $p.ExitCode
    }
    function Assert-Gone([string]$What) {
        for ($i = 0; $i -lt 40 -and (Test-Path -LiteralPath "$dir\TUFU-DB-Tools.exe"); $i++) { Start-Sleep -Milliseconds 500 }
        if (Test-Path -LiteralPath "$dir\TUFU-DB-Tools.exe") { throw "$What left the program behind." }
        if ($key | Where-Object { Test-Path $_ }) { throw "$What left its registry key behind." }
        Write-Host "ok   $What installs, starts and removes itself"
    }
    function Assert-Type([string]$Type) {
        $found = (Get-ItemProperty $home_ -ErrorAction SilentlyContinue).InstallType
        if ($found -ne $Type) { throw "The registry says '$found' instead of '$Type'. Run this script from a normal terminal: some programs give their children a private copy of the registry." }
    }
    # Names and times only: what is in the settings is nobody's business here
    function Get-DataState { @(Get-ChildItem -LiteralPath "$env:LOCALAPPDATA\TUFU-DEV" -Recurse -File -ErrorAction SilentlyContinue | Where-Object Extension -ne ".log" | ForEach-Object { "$($_.FullName) $($_.Length) $($_.LastWriteTimeUtc.Ticks)" }) -join "`n" }
    # A task that starts this copy must go with it, and the task of another copy must stay
    function New-TestTasks {
        foreach ($t in @{ id = "mine"; exe = "$dir\TUFU-DB-Tools.exe" }, @{ id = "other"; exe = "$dir other\TUFU-DB-Tools.exe" }) {
            $null = Register-ScheduledTask -Force -TaskPath "\TUFU-DEV\" -TaskName "TUFU DB Backup $mark-$($t.id)" -Action (New-ScheduledTaskAction -Execute $t.exe -Argument "--run-schedule $mark")
        }
    }
    function Get-TestTasks { (@(Get-ScheduledTask -TaskPath "\TUFU-DEV\" -ErrorAction SilentlyContinue | Where-Object TaskName -like "TUFU DB Backup $mark-*" | ForEach-Object { ($_.TaskName -split "-")[-1] }) | Sort-Object) -join "," }
    function Assert-Tasks([string]$What) {
        if ((Get-TestTasks) -ne "other") { throw "$What left these tasks: $(Get-TestTasks). Only 'other' is right." }
        Write-Host "ok   $What removes the task of its own program, and no other"
    }
    $mark = "installtest" + [guid]::NewGuid().ToString("N").Substring(0, 8)
    $before = Get-DataState
    try {
    $quiet = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART $scope"
    $running = New-Object Threading.Mutex $false, "TUFU-DB-Tools-running"
    try { if (-not (Run-Quiet $setup "$quiet /DIR=`"$dir`"" "Setup EXE")) { throw "The Setup EXE did not stop although the program was running." } } finally { $running.Dispose() }
    if (Test-Path -LiteralPath $dir) { throw "The Setup EXE copied files although the program was running." }
    Write-Host "ok   the Setup EXE stops while the program runs"
    if ($code = Run-Quiet $setup "$quiet /DIR=`"$dir`" /TASKS=`"`"" "Setup EXE") { throw "Setup EXE: exit code $code" }
    Assert-Type "EXE"
    Test-Program "$dir\TUFU-DB-Tools.exe" "program installed by the Setup EXE"
    if ((Run-Quiet "msiexec.exe" "/i `"$msi`" /qn /norestart INSTALLDIR=`"$dir msi`" $msiScope" "MSI") -ne 1603) { throw "The MSI was accepted next to the Setup EXE." }
    Write-Host "ok   the MSI refuses to install next to the Setup EXE"
    New-TestTasks
    if ($code = Run-Quiet "$dir\unins000.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" "uninstall") { throw "Uninstall: exit code $code" }
    Assert-Gone "Setup EXE"
    Assert-Tasks "Setup EXE"
    if ($code = Run-Quiet "msiexec.exe" "/i `"$msi`" /qn /norestart INSTALLDIR=`"$dir`" $msiScope" "MSI") { throw "MSI: exit code $code" }
    Assert-Type "MSI"
    Test-Program "$dir\TUFU-DB-Tools.exe" "program installed by the MSI"
    if (-not (Run-Quiet $setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART $scope /DIR=`"$dir exe`"" "Setup EXE")) { throw "The Setup EXE was accepted next to the MSI." }
    Write-Host "ok   the Setup EXE refuses to install next to the MSI"
    Remove-Item -LiteralPath "$dir\TUFU-DB-Tools.exe" -Confirm:$false
    if ($code = Run-Quiet "msiexec.exe" "/fa `"$msi`" /qn /norestart" "MSI repair") { throw "MSI repair: exit code $code" }
    if (-not (Test-Path -LiteralPath "$dir\TUFU-DB-Tools.exe")) { throw "MSI repair did not bring the program back." }
    Write-Host "ok   MSI repair"
    New-TestTasks
    if ($code = Run-Quiet "msiexec.exe" "/x `"$msi`" /qn /norestart" "MSI uninstall") { throw "MSI uninstall: exit code $code" }
    Assert-Gone "MSI"
    Assert-Tasks "MSI"
    }
    finally { Get-ScheduledTask -TaskPath "\TUFU-DEV\" -ErrorAction SilentlyContinue | Where-Object TaskName -like "TUFU DB Backup $mark-*" | Unregister-ScheduledTask -Confirm:$false }
    if ($links | Where-Object { Test-Path -LiteralPath $_ }) { throw "A shortcut was left behind." }
    if ((Get-DataState) -ne $before) { throw "Settings, schedules or saved data changed during the test." }
    Write-Host "ok   settings and saved data are unchanged, no shortcuts left ($(if ($AllUsers) { "all users" } else { "this user" }))"
}
Write-Host "The release files passed."
