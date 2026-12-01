@echo off
rem One command for a full Derby release: tools\release.py asks for the
rem new version, bumps it everywhere, builds the app and installer,
rem publishes the GitHub Release, and pushes master. This wrapper's only
rem job is finding the 32-bit venv32 interpreter -- the shipped build is
rem 32-bit only (runs on Windows 7/10, 32-bit and 64-bit, from one
rem 32-bit build), so release.py refuses to run under anything else.
rem
rem Usage:
rem     release.bat                 interactive
rem     release.bat 1.3.0           pre-fill the version, still confirms
rem     release.bat 1.3.0 /y        fully unattended
rem     release.bat /dry-run        build + verify installer only

setlocal

set "VENV32_PY=%~dp0venv32\Scripts\python.exe"

if not exist "%VENV32_PY%" (
    echo.
    echo ERROR: venv32 not found at "%VENV32_PY%"
    echo خطأ: لم يتم العثور على venv32 في المسار أعلاه
    echo.
    echo Derby releases must be built with the 32-bit Python 3.8.10 interpreter
    echo ^(venv32^), since the shipped build targets Windows 7 SP1 and Windows 10,
    echo 32-bit and 64-bit, from a single 32-bit build.
    echo يجب بناء إصدارات ديربي بمفسّر بايثون 3.8.10 32-bit ^(venv32^)، لأن
    echo النسخة المُصدَّرة تستهدف ويندوز 7 و10 (32 و64 بت) من بناء 32-بت واحد.
    echo.
    echo Create it, then install the project's dependencies into it:
    echo أنشئه، ثم ثبّت فيه متطلبات المشروع:
    echo     py -3.8-32 -m venv venv32
    echo     venv32\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
    echo.
    exit /b 1
)

"%VENV32_PY%" "%~dp0tools\release.py" %*
exit /b %ERRORLEVEL%
