# Run as the Windows account that will use the application, not as a different administrator.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = & py -3.12 -c "import sys; from pathlib import Path; print(Path(sys.executable).with_name('pythonw.exe'))"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $python)) { throw 'Python 3.12 GUI executable not found.' }
$shell = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$link = $shell.CreateShortcut((Join-Path $desktop 'Eye Contact Studio.lnk'))
$link.TargetPath = $python
$link.Arguments = '"' + (Join-Path $root 'main.py') + '"'
$link.WorkingDirectory = $root
$link.IconLocation = (Join-Path $root 'data\Icon.ico') + ',0'
$link.Description = 'Eye Contact Studio 2.0.0'
$link.Save()
Write-Host 'Desktop shortcut created. If launch fails, use src\launch_windows.bat to see errors.'
