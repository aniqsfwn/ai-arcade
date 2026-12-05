@echo off
rem Installs AI Arcade for this Windows user: copies the program to your own Programs folder and adds
rem "AI Arcade" and "AI Arcade settings" to the Start menu. Nothing else is installed and no administrator
rem rights are needed. Your accounts, saves and settings live in %LOCALAPPDATA%\AIArcade and are kept when
rem you install a newer version over this one.
setlocal
set "DEST=%LOCALAPPDATA%\Programs\AI Arcade"
echo Installing AI Arcade to "%DEST%" ...
robocopy "%~dp0AIArcade" "%DEST%" /MIR /NFL /NDL /NJH /NJS /NP /R:1 /W:1 >nul
if errorlevel 8 (
  echo The files could not be copied. Close AI Arcade if it is running and try again.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w = New-Object -ComObject WScript.Shell; $menu = [Environment]::GetFolderPath('Programs'); $a = $w.CreateShortcut((Join-Path $menu 'AI Arcade.lnk')); $a.TargetPath = (Join-Path $env:DEST 'AI Arcade.cmd'); $a.WorkingDirectory = $env:DEST; $a.Description = 'Play AI Arcade'; $a.Save(); $b = $w.CreateShortcut((Join-Path $menu 'AI Arcade settings.lnk')); $b.TargetPath = (Join-Path $env:DEST 'AI Arcade.cmd'); $b.Arguments = '--setup'; $b.WorkingDirectory = $env:DEST; $b.Description = 'Change the model key or the email for AI Arcade'; $b.Save()"
echo.
echo Installed. Open "AI Arcade" from the Start menu to play.
echo To remove it, delete "%DEST%" and the two Start menu entries; your data stays in %LOCALAPPDATA%\AIArcade.
pause
