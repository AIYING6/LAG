# Create desktop shortcut "无人机集群验证仿真平台"
# Usage: .\scripts\install_desktop_shortcut.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $PSScriptRoot "start_gui.ps1"
$vbs = Join-Path $PSScriptRoot "launch_gui_silent.vbs"
$iconPath = Join-Path $PSScriptRoot "assets\uav_swarm_platform_v2.ico"

if (-not (Test-Path $launcher)) {
    throw "Launcher not found: $launcher"
}
if (-not (Test-Path $iconPath)) {
    throw "Icon not found: $iconPath"
}

$vbsBody = @"
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "$root"
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""$launcher""", 0, False
"@
Set-Content -Path $vbs -Value $vbsBody -Encoding ASCII

$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutName = "无人机集群验证仿真平台.lnk"
$lnkPath = Join-Path $desktop $shortcutName

# Remove legacy English shortcut if present
$legacyLnk = Join-Path $desktop "LAG Cluster Control.lnk"
if (Test-Path $legacyLnk) {
    Remove-Item -Force $legacyLnk
}

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($lnkPath)
$sc.TargetPath = "wscript.exe"
$sc.Arguments = "`"$vbs`""
$sc.WorkingDirectory = $root
$sc.WindowStyle = 7
$sc.Description = "无人机集群验证仿真平台"
$sc.IconLocation = "$iconPath,0"
$sc.Save()

Write-Host "Desktop shortcut created: $lnkPath" -ForegroundColor Green
Write-Host "Double-click to open: http://localhost:3001/battlefield?mode=cluster"
Write-Host "Or run: .\scripts\start_gui.ps1"
