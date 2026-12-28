<#
Inno Setup and WiX for the workflows of GitHub: the same files that winget offers, checked against their known SHA-256.
On your own computer use winget instead: docs\BUILD_MSI.md
#>
. "$PSScriptRoot\common.ps1"
if (-not $env:RUNNER_TEMP) { throw "This script is only for GitHub Actions." }
$tools = @(
    @{ url = "https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe"; sha = "9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732"; args = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS" },
    @{ url = "https://github.com/wixtoolset/wix3/releases/download/wix3141rtm/wix314.exe"; sha = "6bf6d03d6923d9ef827ae1d943b90b42b8ebb1b0f68ef6d55f868fa34c738a29"; args = "/quiet /norestart" })
$ProgressPreference = "SilentlyContinue"
foreach ($t in $tools) {
    $name = Split-Path $t.url -Leaf
    $file = Join-Path $env:RUNNER_TEMP $name
    Invoke-WebRequest -UseBasicParsing $t.url -OutFile $file -TimeoutSec 120
    if ((Get-FileHash $file).Hash -ne $t.sha) { throw "Wrong checksum: $($t.url)" }
    # Not -Wait: that also waits for programs which the setup leaves running, for example Windows' own .NET service
    $p = Start-Process $file -ArgumentList $t.args -PassThru
    $null = $p.Handle
    if (-not $p.WaitForExit(300000)) { throw "$name did not end within 5 minutes." }
    # 1638: another version is already on the runner
    if ($p.ExitCode -notin 0, 1638, 3010) { throw "$name ended with $($p.ExitCode)" }
    Write-Host "ok   $name ($($p.ExitCode))"
}
