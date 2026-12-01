@echo off
setlocal
call "%~dp0config.bat"
if not "%~1"=="" set "PORT=%~1"
arduino-cli upload --fqbn "%FQBN%" --port "%PORT%" --input-dir "%~dp0build" "%~dp0."
exit /b %errorlevel%
