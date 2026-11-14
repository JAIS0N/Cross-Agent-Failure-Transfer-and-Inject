@echo off
REM ============================================================
REM  Steps 2 + 3 of Prof. Hailu's Oct 8 plan (overnight run).
REM   Step 2: 12 new tasks where a failed action is costly
REM           (strict, step budget, side effects, vague errors)
REM   Step 3: 5 warning designs vs the current one
REM  23 tasks x 8 settings x 4 models x 2 passes = 1472 runs,
REM  about 7-8 hours. Pass 1 finishes first (about 4 h).
REM  Resumable: if it stops, double-click this file again.
REM  The PC is kept awake while it runs (and only then).
REM  Do NOT run anything else that uses the GPU meanwhile.
REM  Log: step23_log.txt   Output: bench_results_step23\
REM ============================================================
setlocal
set HERE=%~dp0
set PY=%HERE%.venv\Scripts\python.exe
set LOG=%HERE%step23_log.txt
cd /d "%HERE%"
echo ===== Steps 2+3 started %DATE% %TIME% ===== >> "%LOG%"
if not exist "%PY%" ( echo .venv not found & pause & exit /b 1 )

echo [1/4] Installing openai (if missing)...
"%PY%" -m pip install --quiet openai >> "%LOG%" 2>&1

echo [2/4] Offline tests (no Ollama)...
"%PY%" -m pytest pfti\tests\test_bench.py pfti\tests\test_review_fixes.py pfti\tests\test_step23.py -q >> "%LOG%" 2>&1
if errorlevel 1 ( echo Tests FAILED - see step23_log.txt & pause & exit /b 1 )
echo   passed.

echo [3/4] Running the real experiment (progress and ETA in step23_log.txt)...
"%PY%" -u -m pfti.bench.run_step23 --repeats 2 --save-traces --out bench_results_step23 >> "%LOG%" 2>&1
if errorlevel 2 ( echo Stopped: Ollama not answering. Start Ollama, then run this file again. & pause & exit /b 2 )

echo [4/4] Building the summary...
"%PY%" -m pfti.eval.step23_analyze bench_results_step23 >> "%LOG%" 2>&1
(echo ===== DONE %DATE% %TIME% ===== ) >> "%LOG%"
echo.
echo Done. Open bench_results_step23\summary.md
pause
endlocal
