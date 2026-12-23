@echo off
setlocal
title FaceAuth - Attendance System
cd /d "%~dp0"
set "VPY=%~dp0venv\Scripts\python.exe"

rem A venv copied from another PC does not start. In that case it is built again.
"%VPY%" -c "pass" >nul 2>&1
if not errorlevel 1 goto :libraries

set "PY="
for %%V in (3.13 3.12 3.11 3.10 3.14) do if not defined PY call :try py -%%V
if not defined PY call :try python
if not defined PY goto :no_python
echo Preparing the app with: %PY%
%PY% -m venv --clear venv
if errorlevel 1 goto :error

:libraries
"%VPY%" -W ignore -c "import face_recognition, django, reportlab, cv2, PIL" >nul 2>&1
if not errorlevel 1 goto :start
echo.
echo Installing libraries. This happens only once, needs internet and takes a few minutes...
echo.
"%VPY%" -m pip install --disable-pip-version-check --only-binary=dlib-bin -r requirements-tkinter.txt
if errorlevel 1 goto :error
rem --no-deps: face-recognition asks for "dlib", which needs a C++ compiler. dlib-bin replaces it.
"%VPY%" -m pip install --disable-pip-version-check --no-deps face-recognition==1.3.0
if errorlevel 1 goto :error

:start
if not exist db.sqlite3 "%VPY%" -W ignore manage.py migrate --verbosity 0
if errorlevel 1 goto :error
if /i "%~1"=="account" goto :account
"%VPY%" -W ignore run_tkinter.py
if errorlevel 1 goto :error
exit /b 0

:account
echo.
echo Create a login account. The password stays invisible while you type it.
echo.
"%VPY%" -W ignore manage.py createsuperuser
if errorlevel 1 goto :error
echo.
echo Done. Now start the app with run_app.bat
pause
exit /b 0

:try
%* -c "import sys, tkinter; sys.exit(not ((3, 10) <= sys.version_info[:2] <= (3, 14) and sys.maxsize > 2**32))" >nul 2>&1
if not errorlevel 1 set "PY=%*"
exit /b 0

:no_python
echo.
echo Python was not found, or its version does not work with this app.
echo Install Python 3.13 (64-bit) from https://www.python.org/downloads/
echo and tick "Add Python to PATH" in the installer. Then run this file again.
echo.
pause
exit /b 1

:error
echo.
echo Something went wrong. Please read the message above.
pause
exit /b 1
