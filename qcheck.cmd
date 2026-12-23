@echo off
REM Repo-local qcheck launcher - no pip install required.
REM Code lives in the reis-quality-checks plugin; client data in reis-quality-toolkit.
REM Preserves the caller's current directory (project discovery walks up from it).
setlocal
set "_QC=%~dp0.claude\plugins\reis-quality-checks\qcheck.py"
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 "%_QC%" %*
) else (
    python "%_QC%" %*
)
exit /b %errorlevel%
