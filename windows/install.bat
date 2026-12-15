@echo off
echo [1/3] Installing mpv media backend via winget...
winget install -e --id mpv.net --accept-source-agreements --accept-package-agreements || winget install -e --id shinchiro.mpv --accept-source-agreements --accept-package-agreements

echo [2/3] Installing Python dependencies...
pip install -r "%~dp0requirements.txt"

echo [3/3] Creating Desktop Shortcut...
powershell -Command "$s=(New-Object -COM WScript.Shell).CreateShortcut('%USERPROFILE%\Desktop\VoxLite.lnk');$s.TargetPath='pythonw.exe';$s.Arguments='"%~dp0voxlite_win.py"';$s.Save()"

echo Done! Launch VoxLite from your Desktop or press Alt+G after selecting text.
pause
