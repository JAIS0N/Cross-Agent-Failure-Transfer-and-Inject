@echo off
REM ============================================================
REM  About 15-minute check before the overnight Step 4 run.
REM  One small model (qwen2.5:3b), the 12 Step 4 tasks,
REM  3 settings (without, current, new PFTI), 1 pass = 36 runs.
REM  Checks the new tasks and settings work against real Ollama.
REM  Output: smoke_step4\   Log: step4_smoke_log.txt
REM ============================================================
setlocal
set HERE=%~dp0
set PY=%HERE%.venv\Scripts\python.exe
set LOG=%HERE%step4_smoke_log.txt
cd /d "%HERE%"
echo ===== Step 4 smoke test started %DATE% %TIME% ===== > "%LOG%"
if not exist "%PY%" ( echo .venv not found & pause & exit /b 1 )
"%PY%" -m pip install --quiet openai >> "%LOG%" 2>&1
echo [1/3] Offline tests...
"%PY%" -m pytest pfti\tests\test_step23.py pfti\tests\test_step4.py -q >> "%LOG%" 2>&1
if errorlevel 1 ( echo Tests FAILED - see step4_smoke_log.txt & pause & exit /b 1 )
echo [2/3] 36 real runs with qwen2.5:3b (watch the progress below)...
"%PY%" -u -m pfti.bench.run_step23 --models qwen2.5:3b --repeats 1 --modes off,inject,pfti4 --scenarios step4 --save-traces --out smoke_step4
if errorlevel 1 ( echo Smoke test STOPPED - is Ollama running? & pause & exit /b 1 )
echo [3/3] Summary...
"%PY%" -m pfti.eval.step4_analyze smoke_step4 >> "%LOG%" 2>&1
echo.
echo Smoke test done. If you saw no errors, run run_step4.bat tonight.
pause
endlocal
