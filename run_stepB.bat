@echo off
REM ============================================================
REM  Step B (Prof. Hailu, Nov 13): evidence-based expiry, the
REM  "what worked" ablation and the missing counter-case.
REM  36 tasks x 7 settings x 4 models x 2 passes = 2016 runs.
REM  Pass 1 (all settings, ~6 h) finishes first and stands alone;
REM  pass 2 (~6 h) can run on a second night.
REM  Resumable: double-click again to continue where it stopped.
REM  Log: stepB_log.txt   Output: bench_results_stepB\
REM ============================================================
setlocal
set HERE=%~dp0
set PY=%HERE%.venv\Scripts\python.exe
set LOG=%HERE%stepB_log.txt
cd /d "%HERE%"
echo ===== Step B started %DATE% %TIME% ===== >> "%LOG%"
if not exist "%PY%" ( echo .venv not found & pause & exit /b 1 )
"%PY%" -m pip install --quiet openai >> "%LOG%" 2>&1
echo [1/3] Offline tests (no Ollama)...
"%PY%" -m pytest pfti\tests\test_step23.py pfti\tests\test_step4.py -q >> "%LOG%" 2>&1
if errorlevel 1 ( echo Tests FAILED - see stepB_log.txt & pause & exit /b 1 )
echo   passed.
echo [2/3] Running (progress and ETA in stepB_log.txt)...
"%PY%" -u -m pfti.bench.run_step23 --repeats 2 --modes pfti4,pfti4_noclass,pfti4_nocause,pfti4_noalt,pfti4_noexpire,inject,off --scenarios step4all --save-traces --out bench_results_stepB >> "%LOG%" 2>&1
if errorlevel 2 ( echo Stopped: Ollama not answering. Restart Ollama, then run this file again. & pause & exit /b 2 )
echo [3/3] Building the summary...
"%PY%" -m pfti.eval.stepB_analyze bench_results_stepB >> "%LOG%" 2>&1
(echo ===== DONE %DATE% %TIME% ===== ) >> "%LOG%"
echo Done. Open bench_results_stepB\summary.md
pause
endlocal
