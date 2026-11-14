@echo off
REM ============================================================
REM  Commits all Step 1-4 work with the message in _commit_msg.txt
REM  Output also saved to git_commit_log.txt
REM ============================================================
setlocal
cd /d "%~dp0"
where git >nul 2>&1 || ( echo git is not installed or not on PATH. & pause & exit /b 1 )
for /f "delims=" %%e in ('git config user.email') do set GEMAIL=%%e
if "%GEMAIL%"=="" (
  echo git does not know who you are yet. Run these two lines once, then run this file again:
  echo   git config --global user.name "Jaison Menezes"
  echo   git config --global user.email "you@example.com"
  pause & exit /b 1
)
if exist ".git\index.lock" (
  echo Another git command seems to be running, or one crashed.
  echo If no git window is open, delete .git\index.lock and run this file again.
  pause & exit /b 1
)
git add -A > git_commit_log.txt 2>&1
git commit -F _commit_msg.txt >> git_commit_log.txt 2>&1
set RC=%ERRORLEVEL%
type git_commit_log.txt
echo.
if %RC%==0 ( echo Committed. Run "git push" if you also want it on GitHub. ) else ( echo Commit FAILED - send me git_commit_log.txt )
pause
endlocal
