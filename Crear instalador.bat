@echo off
rem Compila Velox.exe y crea el instalador dist\VeloxSetup-<version>.exe
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller || goto :error
python tools\build_installer.py || goto :error
echo.
echo Listo: el instalador esta en la carpeta dist
pause
exit /b 0
:error
echo.
echo Hubo un error creando el instalador.
pause
exit /b 1
