# Creates Desktop and Start Menu shortcuts for ekagra. Scientific
param([Parameter(Mandatory=$true)][string]$AppDir)
$shell  = New-Object -ComObject WScript.Shell
$pyw    = Join-Path $AppDir '.venv\Scripts\pythonw.exe'
$script = Join-Path $AppDir 'app.py'
$icon   = Join-Path $AppDir 'static\img\icon.ico'
$places = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))
foreach ($p in $places) {
  $lnk = $shell.CreateShortcut((Join-Path $p 'ekagra. Scientific.lnk'))
  $lnk.TargetPath       = $pyw
  $lnk.Arguments        = '"' + $script + '"'
  $lnk.WorkingDirectory = $AppDir
  $lnk.IconLocation     = $icon
  $lnk.Description      = 'ekagra. Scientific - research-paper companion'
  $lnk.Save()
}
Write-Host 'Shortcuts created on the Desktop and in the Start Menu.'
