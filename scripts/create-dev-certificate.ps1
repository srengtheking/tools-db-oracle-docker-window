<#
Creates the self-signed certificate CN=TUFU-DEV for development signing, or shows the one that exists.
The private key stays in your Windows user store and cannot be exported, unless you use -Exportable.
Nothing is added to the trusted certificates: Windows still says "unknown publisher" on every computer.

  .\scripts\create-dev-certificate.ps1 -PublicCertificate release\TUFU-DB-Tools-CodeSigning.cer
#>
param([string]$PublicCertificate, [int]$Years = 5, [switch]$Exportable)
. "$PSScriptRoot\common.ps1"
$cert = Get-SigningCertificate Development -Optional
if ($cert) { Write-Host "The existing certificate is used again." }
else {
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $Subject -FriendlyName "TUFU-DEV code signing (self-signed)" `
        -KeyAlgorithm RSA -KeyLength 3072 -HashAlgorithm SHA256 -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddYears($Years) `
        -KeyExportPolicy $(if ($Exportable) { "Exportable" } else { "NonExportable" })
    Write-Host "A new certificate was created."
}
if ($PublicCertificate) {
    $file = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($PublicCertificate)
    [IO.File]::WriteAllBytes($file, $cert.Export([Security.Cryptography.X509Certificates.X509ContentType]::Cert))   # public part only
}
[pscustomobject]@{ Subject = $cert.Subject; Thumbprint = $cert.Thumbprint; Valid = "$($cert.NotBefore.ToString('yyyy-MM-dd')) to $($cert.NotAfter.ToString('yyyy-MM-dd'))"; PublicFile = $PublicCertificate }
