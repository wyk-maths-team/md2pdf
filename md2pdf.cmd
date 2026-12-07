@echo off
rem md2pdf - Windows launcher, keeps the repo path independent of the cwd.
setlocal
python "%~dp0md2pdf.py" %*
exit /b %ERRORLEVEL%
