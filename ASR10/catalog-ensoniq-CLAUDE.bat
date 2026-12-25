@echo off
rem Catalogues a folder of Ensoniq floppy images: what is on each disk, and which disks
rem each bank needs.
rem
rem   catalog-ensoniq-CLAUDE.bat                    this folder
rem   catalog-ensoniq-CLAUDE.bat M:\...\Floppies    that folder
rem
rem Double-click it to catalogue the folder it sits in. Needs Python and
rem ensoniq_catalog-CLAUDE.py, ensoniq_copy-CLAUDE.py and ensoniq_bank-CLAUDE.py beside
rem it. Reads only: it writes CATALOG.md and touches nothing else.
setlocal

set HERE=%~dp0
set SRC=%~1
if "%SRC%"=="" set SRC=%CD%

python --version >nul 2>&1
if errorlevel 9009 goto nopython
if not exist "%HERE%ensoniq_catalog-CLAUDE.py" goto noscript

echo.
echo Cataloguing %SRC%
echo.
python "%HERE%ensoniq_catalog-CLAUDE.py" "%SRC%"
echo.
echo CATALOG.md lists every disk, every file, and for each bank the disks it needs.
echo Open it in any text editor, or in Word.
goto done

:nopython
echo.
echo Python is not installed on this machine. Install it, or run the catalogue on the Pi:
echo   python3 ensoniq_catalog-CLAUDE.py ^<folder^>
goto done

:noscript
echo.
echo ensoniq_catalog-CLAUDE.py is not in %HERE%
echo It needs ensoniq_copy-CLAUDE.py and ensoniq_bank-CLAUDE.py beside it too.

:done
echo.
pause
endlocal
