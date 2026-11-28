param(
    [string]$Root = $PSScriptRoot
)

$ErrorActionPreference = "Stop"
$version = "2.1.1"
$dist = Join-Path $Root "dist\BigScreenTerminal"
$release = Join-Path $Root "release"
$staging = Join-Path $Root "build\release-staging"
$portableName = "BigScreenTerminal-v$version-portable.zip"
$setupName = "BigScreenTerminal-v$version-Setup.exe"

if (-not (Test-Path (Join-Path $dist "BigScreenTerminal.exe"))) {
    throw "Missing $dist\BigScreenTerminal.exe. Run the PyInstaller build first."
}

if (Test-Path $release) {
    Remove-Item -LiteralPath $release -Recurse -Force
}
if (Test-Path $staging) {
    Remove-Item -LiteralPath $staging -Recurse -Force
}
New-Item -ItemType Directory -Path $release, $staging | Out-Null

$portablePath = Join-Path $release $portableName
Compress-Archive -Path $dist -DestinationPath $portablePath -CompressionLevel Optimal

$payloadPath = Join-Path $staging "payload.zip"
Compress-Archive -Path $dist -DestinationPath $payloadPath -CompressionLevel Optimal
Copy-Item (Join-Path $Root "installer\setup.cmd") $staging
Copy-Item (Join-Path $Root "installer\install.ps1") $staging

$sedPath = Join-Path $staging "BigScreenTerminal.sed"
$setupPath = Join-Path $release $setupName
$setupCmdPath = Join-Path $staging "setup.cmd"
$installScriptPath = Join-Path $staging "install.ps1"
$sedLines = @(
    "[Version]",
    "Class=IEXPRESS",
    "SEDVersion=3",
    "[Options]",
    "PackagePurpose=InstallApp",
    "ShowInstallProgramWindow=0",
    "HideExtractAnimation=1",
    "UseLongFileName=1",
    "InsideCompressed=1",
    "CAB_FixedSize=0",
    "CAB_ResvCodeSigning=0",
    "RebootMode=N",
    "InstallPrompt=%InstallPrompt%",
    "DisplayLicense=",
    "FinishMessage=%FinishMessage%",
    "TargetName=$setupPath",
    "FriendlyName=BigScreenTerminal v$version",
    "AppLaunched=setup.cmd",
    "PostInstallCmd=<None>",
    "AdminQuietInstCmd=",
    "UserQuietInstCmd=",
    "SourceFiles=SourceFiles",
    "",
    "[SourceFiles]",
    "SourceFiles0=$staging",
    "",
    "[SourceFiles0]",
    "%FILE0%=payload.zip",
    "%FILE1%=setup.cmd",
    "%FILE2%=install.ps1",
    "",
    "[Strings]",
    "InstallPrompt=Install BigScreenTerminal v$version",
    "FinishMessage=BigScreenTerminal v$version installation completed.",
    "FILE0=payload.zip",
    "FILE1=setup.cmd",
    "FILE2=install.ps1"
)
$sedLines -join [Environment]::NewLine | Set-Content -LiteralPath $sedPath -Encoding ASCII

$iexpress = Join-Path $env:SystemRoot "System32\iexpress.exe"
if (-not (Test-Path $iexpress)) {
    throw "Windows IExpress was not found."
}
$proc = Start-Process -FilePath $iexpress -ArgumentList @("/N", "/Q", $sedPath) -Wait -PassThru
if ($proc.ExitCode -ne 0) {
    throw "IExpress exited with code $($proc.ExitCode)."
}
if (-not (Test-Path $setupPath) -or (Get-Item -LiteralPath $setupPath).Length -lt 1MB) {
    throw "IExpress installer generation failed or produced an incomplete file."
}

Write-Host "Portable: $portablePath"
Write-Host "Installer: $setupPath"
