@echo off
rem Reads Ensoniq EPS / EPS-16+ / ASR-10 floppies and leaves plain images the ASR-10
rem tools can use. Windows 2000 / XP / 7 / 10 / 11, with SAMdisk and fdrawcmd.sys.
rem
rem   read-ensoniq-CLAUDE.bat              insert a disk, press Enter, repeat
rem   read-ensoniq-CLAUDE.bat AD-003       read one disk, saved as AD-003.img
rem   read-ensoniq-CLAUDE.bat AD-003 b:    the same, from drive B:
rem   read-ensoniq-CLAUDE.bat /convert     unwrap every container already in this folder
rem
rem SAMdisk is read into first, because its container keeps a record of what was on
rem every track, and that is then unwrapped into a plain .img. Only .img files are left
rem in the folder; the containers go into containers\ in case a disk needs a second
rem try.
rem
rem With Python here the unwrapping is done by ensoniq_fromdsk-CLAUDE.py, which names
rem the image after the disk's own label, fills any unreadable sector so nothing
rem after it shifts, and says whether the disk came off whole. Without Python,
rem SAMdisk does the unwrapping and you name the disks yourself.
setlocal

set DRV=%~2
if "%DRV%"=="" set DRV=a:
set HERE=%~dp0
set PY=
set NUM=0

rem "where" is not on Windows XP, so each tool is asked for its version instead: a
rem command cmd.exe cannot find comes back as 9009.
python --version >nul 2>&1
if errorlevel 9009 goto nopython
if not exist "%HERE%ensoniq_fromdsk-CLAUDE.py" goto noscript
set PY=python "%HERE%ensoniq_fromdsk-CLAUDE.py"
goto ready

:nopython
echo Note: Python is not installed here, so SAMdisk will do the unwrapping and the
echo images keep the names you type. Everything still works.
echo.
goto ready

:noscript
echo Note: ensoniq_fromdsk-CLAUDE.py is not next to this script, so SAMdisk will do the
echo unwrapping. Put it here to have images named after each disk's own label.
echo.

:ready
if /i "%~1"=="/convert" goto convertall

rem Only reading a disk needs SAMdisk and the driver; converting does not.
samdisk --version >nul 2>&1
if errorlevel 9009 goto nosamdisk

if not "%~1"=="" goto single

echo.
echo Reading Ensoniq floppies from %DRV%.
echo.
echo Put a disk in and press Enter. Type a name first if you want to choose it;
if defined PY echo otherwise the image is named after the disk's own label.
if not defined PY echo without Python here you must type a name for each disk.
echo Type q and press Enter when you have finished.
echo.

:loop
set NAME=
set /p NAME=disk (Enter to read, name, or q): 
if /i "%NAME%"=="q" goto done
if not "%NAME%"=="" goto gotname
if not defined PY echo   a name is needed without Python. Type one.
if not defined PY goto loop
set /a NUM=%NUM%+1
set NAME=disk%NUM%
:gotname
call :one "%NAME%"
echo.
goto loop

:single
call :one "%~1"
goto done

rem --- read one disk -------------------------------------------------------------
:one
set DISK=%~1
echo === %DISK% ===
echo Pass 1 of 2: reading every track and working out how many sectors it holds.
echo              A minute or two. Noise from the drive is normal.
samdisk %DRV% "%DISK%.dsk" -c80 -h2
if errorlevel 1 goto readfail
echo Pass 2 of 2: unwrapping that into a plain image.
if defined PY goto pyconv
samdisk "%DISK%.dsk" "%DISK%.img"
if errorlevel 1 goto readfail
call :checksize "%DISK%.img"
goto tidy
:pyconv
%PY% "%DISK%.dsk" --by-label

:tidy
rem Only .img files are left here: the plain images the ASR-10 reads. SAMdisk's own
rem container goes into containers\, keeping its .dsk name - it is one, and calling a
rem container .img is exactly what made a shelf of perfectly good reads look unreadable.
rem It is worth keeping: it records which sectors gave trouble, and ensoniq_merge can
rem use a second try of the same disk.
if not exist "%DISK%.dsk" goto :eof
if not exist containers md containers
move /y "%DISK%.dsk" containers\ >nul
goto :eof

rem --- unwrap every .dsk already here --------------------------------------------
:convertall
echo.
echo Unwrapping every disk container in this folder into a plain image.
echo.
if not defined PY goto convneedssam
%PY% . --by-label
goto done
:convneedssam
samdisk --version >nul 2>&1
if errorlevel 9009 goto noneither
for %%F in (*.dsk) do echo === %%~nF === & samdisk "%%F" "%%~nF.img" & call :checksize "%%~nF.img"
goto done

:noneither
echo Converting needs either Python with ensoniq_fromdsk-CLAUDE.py next to this script,
echo or SAMdisk on the PATH. Neither is here. Python is the better of the two: it finds
echo the containers whatever they are named, names each image after the disk's
echo label, and will not overwrite anything.
goto done

rem --- is it a whole disk? --------------------------------------------------------
:checksize
set BYTES=0
for %%A in (%1) do set BYTES=%%~zA
echo   wrote %~1, %BYTES% bytes
if "%BYTES%"=="1638400" echo   a whole ASR-10 high density disk, 1600 KB. Good.
if "%BYTES%"=="1638400" goto :eof
if "%BYTES%"=="819200" echo   a whole EPS double density disk, 800 KB. Good.
if "%BYTES%"=="819200" goto :eof
echo   NOT a whole disk. Some tracks did not read. Read it again under another name
echo   and combine the tries with ensoniq_merge-CLAUDE.py.
goto :eof

:readfail
echo.
echo SAMdisk could not read %DISK%. Usual causes: fdrawcmd.sys not installed or the
echo machine not rebooted since, no disk in %DRV%, or the drive is a USB one - a USB
echo floppy drive cannot do this whatever software is used, because its own controller
echo only ever speaks PC format.
goto :eof

:nosamdisk
echo.
echo SAMdisk is not on the PATH. Put SAMdisk.exe in this folder, or add it to PATH,
echo and install fdrawcmd.sys first - without that driver SAMdisk cannot touch a real
echo floppy drive at all. Both are at simonowen.com.
echo.

:done
endlocal
