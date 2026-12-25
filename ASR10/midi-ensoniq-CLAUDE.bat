@echo off
rem Pulls the sequences and songs off Ensoniq floppy images as standard MIDI files.
rem
rem   midi-ensoniq-CLAUDE.bat                    this folder
rem   midi-ensoniq-CLAUDE.bat M:\...\Floppies    that folder
rem
rem Double-click it to do the folder it sits in. Needs Python and
rem ensoniq_midi-CLAUDE.py with ensoniq_copy-CLAUDE.py beside it. Reads only: the
rem images are opened for reading and only MIDI files are written.
setlocal

set HERE=%~dp0
set SRC=%~1
if "%SRC%"=="" set SRC=%CD%

python --version >nul 2>&1
if errorlevel 9009 goto nopython
if not exist "%HERE%ensoniq_midi-CLAUDE.py" goto noscript

echo.
echo Looking for sequences and songs in %SRC%
echo.
python "%HERE%ensoniq_midi-CLAUDE.py" "%SRC%"
echo.
echo A sequence becomes one .mid. A song becomes the whole arrangement as one .mid,
echo its sequences separately in a -parts folder, and a .txt listing the steps.
echo.
echo Track n plays on MIDI channel n: a sequence does not record the channel, that
echo lives with the instrument. Use --channels to choose others.
goto done

:nopython
echo.
echo Python is not installed on this machine. Install it, or run this on the Pi:
echo   python3 ensoniq_midi-CLAUDE.py ^<folder^>
goto done

:noscript
echo.
echo ensoniq_midi-CLAUDE.py is not in %HERE%
echo It needs ensoniq_copy-CLAUDE.py beside it too.

:done
echo.
pause
endlocal
