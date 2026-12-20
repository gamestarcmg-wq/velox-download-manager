@echo off
rem Abre Velox Download Manager sin ventana de consola.
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0main.py" %*
) else (
    start "" pyw "%~dp0main.py" %*
)
