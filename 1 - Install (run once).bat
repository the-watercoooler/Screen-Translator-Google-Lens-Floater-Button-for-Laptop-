@echo off
title Screen Translator - Install
cd /d "%~dp0"
echo.
echo  Installing Screen Translator (one time, takes 2-5 minutes)...
echo.
python --version >nul 2>&1
if errorlevel 1 (
    echo  Python is not installed.
    echo  Install Python 3.12 from https://www.python.org/downloads/
    echo  and TICK "Add python.exe to PATH" on the first screen of the installer.
    echo  Then run this file again.
    echo.
    pause
    exit /b 1
)
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo  Install FAILED - send a screenshot of this window to whoever shared the tool.
    pause
    exit /b 1
)
echo.
echo  Creating a "Screen Translator" icon on your Desktop...
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Screen Translator.lnk'); $s.TargetPath=(Get-Command pythonw).Source; $s.Arguments='\"%~dp0screen_translator.py\"'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo.
echo  Done. Double-click "Screen Translator" on your Desktop to start.
echo.
pause
