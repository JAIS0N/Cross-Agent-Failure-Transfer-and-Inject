@echo off
REM ============================================================
REM  5-10 minute check before the overnight run (run_step23.bat).
REM  One small model (qwen2.5:3b), the 12 new tasks, 4 settings,
REM  1 pass = 48 runs. Checks that the new tasks and warning
REM  designs work against real Ollama. Output: smoke_step23\
REM ============================================================
setlocal
set HERE=%~dp0
set PY=%HERE%.venv\Scripts\python.exe
set LOG=%HERE%step23_smoke_log.txt
cd /d "%HERE%"
echo ===== Smoke test started %DATE% %TIME% ===== > "%LOG%"
if not exist "%PY%" ( echo .venv not found & pause & exit /b 1 )
"%PY%" -m pip install --quiet openai >> "%LOG%" 2>&1
echo [1/3] Offline tests...
"%PY%" -m pytest pfti\tests\test_step23.py -q >> "%LOG%" 2>&1
if errorlevel 1 ( echo Tests FAILED - see step23_smoke_log.txt & pause & exit /b 1 )
echo [2/3] 48 real runs with qwen2.5:3b (watch the progress below)...
"%PY%" -u -m pfti.bench.run_step23 --models qwen2.5:3b --repeats 1 --modes off,inject,separate_msg,hardblock --scenarios step2 --save-traces --out smoke_step23
if errorlevel 1 ( echo Smoke test STOPPED - is Ollama running? & pause & exit /b 1 )
echo [3/3] Summary...
"%PY%" -m pfti.eval.step23_analyze smoke_step23 >> "%LOG%" 2>&1
echo.
echo Smoke test done. If you saw no errors, run run_step23.bat tonight.
pause
endlocal
