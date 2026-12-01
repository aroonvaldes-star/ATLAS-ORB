@echo off
rem Abre ATLAS. Despues de instalar tambien puedes usar el acceso "ATLAS" del menu Inicio (Ctrl+Alt+N).
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\ATLAS\venv\Scripts\pythonw.exe" (
  start "" "%LOCALAPPDATA%\ATLAS\venv\Scripts\pythonw.exe" -m atlas servidor --abrir
) else (
  start "" pythonw -m atlas servidor --abrir
)
