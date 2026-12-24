# Right-click > Run with PowerShell (or: powershell -ExecutionPolicy Bypass -File Create-Desktop-Shortcut.ps1)
# Puts a "TB TECH" icon on the Desktop; double-clicking it starts the app and opens the browser.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktop = [Environment]::GetFolderPath("Desktop")
$lnk = Join-Path $desktop "TB TECH.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = Join-Path $root "TB-TECH.bat"
$s.WorkingDirectory = $root
$s.IconLocation = (Join-Path $root "assets\tbtech.ico") + ",0"
$s.WindowStyle = 7      # minimised: the console runs in the taskbar
$s.Description = "TB TECH: TB screening"
$s.Save()
Write-Host "Created $lnk"
