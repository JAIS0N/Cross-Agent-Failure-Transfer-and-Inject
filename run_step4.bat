@echo off
REM ============================================================
REM  Step 4 of Prof. Hailu's Oct 8 plan (overnight run).
REM   Smarter, safer warnings: warn only about real obstacles,
REM   let old warnings expire, match the same failure in other
REM   words, and avoid look-alikes; "what worked" by default.
REM  35 tasks (12 new + 12 Step 2 + 11 earlier) x 6 settings
REM  x 4 models x 2 passes = 1680 runs, about 9-10 hours.
REM  Pass 1 finishes first (about 5 h) and stands on its own.
REM  Resumable: if it stops, double-click this file again
REM  (also fine to finish on a second night).
REM  The PC is kept awake while it runs (and only then).
REM  Do NOT run anything else that uses the GPU meanwhile.
REM  Log: step4_log.txt   Output: bench_results_step4\
REM ============================================================
setlocal
set HERE=%~dp0
set PY=%HERE%.venv\Scripts\python.exe
set LOG=%HERE%step4_log.txt
cd /d "%HERE%"
echo ===== Step 4 started %DATE% %TIME% ===== >> "%LOG%"
if not exist "%PY%" ( echo .venv not found & pause & exit /b 1 )

echo [1/5] Installing openai (if missing)...
"%PY%" -m pip install --quiet openai >> "%LOG%" 2>&1

echo [2/5] Offline tests (no Ollama)...
"%PY%" -m pytest pfti\tests\test_bench.py pfti\tests\test_review_fixes.py pfti\tests\test_step23.py pfti\tests\test_step4.py -q >> "%LOG%" 2>&1
if errorlevel 1 ( echo Tests FAILED - see step4_log.txt & pause & exit /b 1 )
echo   passed.

echo [3/5] Quick matching test (seconds, no Ollama)...
"%PY%" -m pfti.eval.step4_matching bench_results_step4 >> "%LOG%" 2>&1

echo [4/5] Running the real experiment (progress and ETA in step4_log.txt)...
"%PY%" -u -m pfti.bench.run_step23 --repeats 2 --modes off,inject,pfti4,pfti4_noclass,pfti4_noexpire,pfti4_nocause --scenarios step4all --save-traces --out bench_results_step4 >> "%LOG%" 2>&1
if errorlevel 2 ( echo Stopped: Ollama not answering. Start Ollama, then run this file again. & pause & exit /b 2 )

echo [5/5] Building the summary...
"%PY%" -m pfti.eval.step4_analyze bench_results_step4 >> "%LOG%" 2>&1
(echo ===== DONE %DATE% %TIME% ===== ) >> "%LOG%"
echo.
echo Done. Open bench_results_step4\summary.md
pause
endlocal
