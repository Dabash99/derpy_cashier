@echo off
rem Manual upgrade rehearsal: copies a REAL cafe's derby.db (plus its
rem images/receipts folders) into a throwaway temp folder, points
rem DERBY_DATA_DIR at that copy only (never the real %APPDATA%\Derby),
rem runs the current source tree's migrations against the copy, and
rem prints the schema diff + integrity checks before launching the app
rem on that copy so the owner can click through it.
rem
rem Usage:
rem   tools\rehearse_upgrade.bat "C:\path\to\derby.db" ["C:\path\to\images"] ["C:\path\to\receipts"]
rem
rem Nothing here ever writes to the original file or folders you pass in
rem -- everything happens on copies inside a new temp directory.

setlocal enabledelayedexpansion

if "%~1"=="" (
    echo Usage: tools\rehearse_upgrade.bat "C:\path\to\derby.db" ["images_folder"] ["receipts_folder"]
    exit /b 1
)

set SOURCE_DB=%~1
set SOURCE_IMAGES=%~2
set SOURCE_RECEIPTS=%~3

if not exist "%SOURCE_DB%" (
    echo ERROR: database file not found: %SOURCE_DB%
    exit /b 1
)

set REHEARSAL_ROOT=%TEMP%\derby_rehearse_upgrade_%RANDOM%
echo Creating rehearsal data directory: %REHEARSAL_ROOT%
mkdir "%REHEARSAL_ROOT%" || exit /b 1

copy /Y "%SOURCE_DB%" "%REHEARSAL_ROOT%\derby.db" >nul
echo Copied database: %SOURCE_DB% -^> %REHEARSAL_ROOT%\derby.db

if not "%SOURCE_IMAGES%"=="" (
    if exist "%SOURCE_IMAGES%" (
        echo Copying images folder: %SOURCE_IMAGES%
        xcopy "%SOURCE_IMAGES%" "%REHEARSAL_ROOT%\images\" /E /I /Q >nul
    ) else (
        echo WARNING: images folder not found, skipping: %SOURCE_IMAGES%
    )
)

if not "%SOURCE_RECEIPTS%"=="" (
    if exist "%SOURCE_RECEIPTS%" (
        echo Copying receipts folder: %SOURCE_RECEIPTS%
        xcopy "%SOURCE_RECEIPTS%" "%REHEARSAL_ROOT%\receipts\" /E /I /Q >nul
    ) else (
        echo WARNING: receipts folder not found, skipping: %SOURCE_RECEIPTS%
    )
)

set DERBY_DATA_DIR=%REHEARSAL_ROOT%

echo.
echo === Schema diff + integrity check (current source tree vs. the copied database) ===
"%~dp0..\.venv\Scripts\python.exe" "%~dp0_rehearse_upgrade_report.py" "%REHEARSAL_ROOT%\derby.db"
if errorlevel 1 (
    echo.
    echo REHEARSAL REPORT FAILED -- see errors above. The app will still be
    echo launched below so you can inspect it, but treat this build as
    echo NOT SAFE to ship until the failure is understood.
)

echo.
echo === Launching Derby on the rehearsal copy (DERBY_DATA_DIR=%DERBY_DATA_DIR%) ===
echo Close the app window when you are done reviewing it.
"%~dp0..\.venv\Scripts\python.exe" -m derby

echo.
echo Rehearsal data directory left on disk for inspection: %REHEARSAL_ROOT%
echo Delete it manually once you are done -- it is a throwaway copy, never the original.

endlocal
