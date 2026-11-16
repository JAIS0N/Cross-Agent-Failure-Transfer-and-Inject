@echo off
REM ============================================================
REM  Marks the current commit as the frozen PFTI design (Step B4).
REM  After this, no design or threshold changes (see FROZEN.md).
REM ============================================================
setlocal
cd /d "%~dp0"
where git >nul 2>&1 || ( echo git is not installed or not on PATH. & pause & exit /b 1 )
git rev-parse -q --verify refs/tags/pfti-frozen-v1 >nul 2>&1 && (
  echo The tag pfti-frozen-v1 already exists:
  git show -s --format="  commit %%h  %%ad  %%s" --date=short pfti-frozen-v1
  pause & exit /b 0
)
git tag -a pfti-frozen-v1 -m "PFTI design frozen for Step 5 (see FROZEN.md)"
if errorlevel 1 ( echo Tagging FAILED. & pause & exit /b 1 )
echo Done. The frozen design is tagged:
git show -s --format="  commit %%h  %%ad  %%s" --date=short pfti-frozen-v1
echo.
echo If you also use GitHub, push the tag with:  git push origin pfti-frozen-v1
pause
endlocal
