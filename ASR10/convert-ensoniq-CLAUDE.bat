@echo off
rem Turns disks already read into plain images the ASR-10 tools can use.
rem
rem   convert-ensoniq-CLAUDE.bat                    this folder
rem   convert-ensoniq-CLAUDE.bat M:\...\Floppies    that folder
rem   convert-ensoniq-CLAUDE.bat in out             read from in, write into out
rem
rem Double-click it to do the folder it sits in. Needs Python and
rem ensoniq_fromdsk-CLAUDE.py beside it; it does NOT need SAMdisk or the floppy
rem driver, so it runs on whichever machine holds the images.
rem
rem SAMdisk writes its own container by default, and renaming one to .img does not
rem change what is inside - which is why the tools reject what is in fact a perfectly
rem good read. Files are picked by what is in them, not by what they are called, so a
rem container named .img is found and a plain image is left alone.
rem
rem The converted images go into a "converted" subfolder under the names the originals
rem had, and each original is renamed to <name>-2-be-converted. Nothing is deleted.
setlocal

set HERE=%~dp0
set SRC=%~1
if "%SRC%"=="" set SRC=%CD%
set DST=%~2

python --version >nul 2>&1
if errorlevel 9009 goto nopython
if not exist "%HERE%ensoniq_fromdsk-CLAUDE.py" goto noscript

echo.
echo Looking in %SRC%
echo.
if "%DST%"=="" goto inplace
python "%HERE%ensoniq_fromdsk-CLAUDE.py" "%SRC%" "%DST%" --original-names
goto finished
:inplace
python "%HERE%ensoniq_fromdsk-CLAUDE.py" "%SRC%" --original-names
goto finished

:finished
echo.
echo The converted images are in the "converted" subfolder, under the names the
echo originals had. Each original has been renamed to <name>-2-be-converted so you
echo can see what has been dealt with. Nothing was deleted and nothing overwritten.
echo.
echo Anything reported as not whole should be read again; combine the tries with
echo ensoniq_merge-CLAUDE.py.
goto done

:nopython
echo.
echo Python is not installed on this machine, and this script is only a wrapper round
echo ensoniq_fromdsk-CLAUDE.py. Install Python, or run the conversion on the Pi:
echo   python3 ensoniq_fromdsk-CLAUDE.py ^<folder^> --by-label
goto done

:noscript
echo.
echo ensoniq_fromdsk-CLAUDE.py is not in %HERE%
echo Put it next to this batch file. Both are in the tools folder of the repo.

:done
echo.
pause
endlocal
