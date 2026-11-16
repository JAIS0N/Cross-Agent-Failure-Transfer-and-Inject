@echo off
REM ============================================================
REM  Pushes the current branch and the pfti-frozen-v1 tag to GitHub.
REM  Output also saved to git_push_log.txt
REM ============================================================
setlocal
cd /d "%~dp0"
where git >nul 2>&1 || ( echo git is not installed or not on PATH. & pause & exit /b 1 )
git remote get-url origin >nul 2>&1 || (
  echo No GitHub repository is linked yet. Create an empty repository on github.com,
  echo then run once:  git remote add origin https://github.com/YOUR-NAME/YOUR-REPO.git
  pause & exit /b 1
)
for /f "delims=" %%b in ('git rev-parse --abbrev-ref HEAD') do set BR=%%b
echo Pushing branch %BR% to:
git remote get-url origin
git push -u origin %BR% > git_push_log.txt 2>&1
set RC=%ERRORLEVEL%
git rev-parse -q --verify refs/tags/pfti-frozen-v1 >nul 2>&1 && (
  git push origin pfti-frozen-v1 >> git_push_log.txt 2>&1
) || ( echo Note: tag pfti-frozen-v1 not found - run tag_frozen.bat first to push it too. )
type git_push_log.txt
echo.
if %RC%==0 ( echo Pushed. ) else ( echo Push FAILED - send me git_push_log.txt )
pause
endlocal
