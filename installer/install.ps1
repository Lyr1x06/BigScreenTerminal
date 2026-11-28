$ErrorActionPreference = "Stop"

$installRoot = Join-Path $env:LOCALAPPDATA "BigScreenTerminal"
$tempRoot = Join-Path $env:TEMP ("BigScreenTerminal-install-" + [guid]::NewGuid().ToString("N"))
$programFiles = Join-Path $tempRoot "BigScreenTerminal"

try {
    New-Item -ItemType Directory -Path $tempRoot -Force | Out-Null
    Expand-Archive -LiteralPath (Join-Path $PSScriptRoot "payload.zip") -DestinationPath $tempRoot -Force
    if (-not (Test-Path (Join-Path $programFiles "BigScreenTerminal.exe"))) {
        throw "安装包内容不完整，找不到 BigScreenTerminal.exe。"
    }

    if (Test-Path $installRoot) {
        Remove-Item -LiteralPath $installRoot -Recurse -Force
    }
    Move-Item -LiteralPath $programFiles -Destination $installRoot

    $startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    New-Item -ItemType Directory -Path $startMenu -Force | Out-Null
    $shortcutPath = Join-Path $startMenu "BigScreenTerminal.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = Join-Path $installRoot "BigScreenTerminal.exe"
    $shortcut.WorkingDirectory = $installRoot
    $shortcut.IconLocation = (Join-Path $installRoot "BigScreenTerminal.exe")
    $shortcut.Save()

    Write-Host "BigScreenTerminal v2.1.1 已安装到 $installRoot"
}
finally {
    if (Test-Path $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
