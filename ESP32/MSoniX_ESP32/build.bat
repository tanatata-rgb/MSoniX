@echo off
setlocal
call "%~dp0config.bat"
arduino-cli compile --fqbn "%FQBN%" --output-dir "%~dp0build" "%~dp0."
exit /b %errorlevel%
