@echo off
rem Run the project's dev Python inside the QGIS (OSGeo4W) environment on Windows.
rem Usage: scripts\qgis-python.bat -m pytest
rem Set QGIS_ROOT if QGIS is installed somewhere else. For the 3.44 LTR (Qt5):
rem   set "QGIS_ROOT=C:\Program Files\QGIS 3.44.15"   (uses .venv-ltr)
setlocal
if "%QGIS_ROOT%"=="" set "QGIS_ROOT=C:\Program Files\QGIS 4.0.3"
set "DANAUS_ROOT=%~dp0.."
call "%QGIS_ROOT%\bin\o4w_env.bat"
set "QGIS_APP=qgis"
set "DANAUS_VENV=.venv"
if exist "%OSGEO4W_ROOT%\apps\qgis-ltr\bin" set "QGIS_APP=qgis-ltr"
if exist "%OSGEO4W_ROOT%\apps\qgis-ltr\bin" set "DANAUS_VENV=.venv-ltr"
if exist "%QGIS_ROOT%\bin\qt6_env.bat" call "%QGIS_ROOT%\bin\qt6_env.bat"
if exist "%QGIS_ROOT%\bin\qt5_env.bat" if not exist "%QGIS_ROOT%\bin\qt6_env.bat" call "%QGIS_ROOT%\bin\qt5_env.bat"
path %OSGEO4W_ROOT%\apps\%QGIS_APP%\bin;%PATH%
set "QGIS_PREFIX_PATH=%OSGEO4W_ROOT:\=/%/apps/%QGIS_APP%"
set "QT_PLUGIN_PATH=%OSGEO4W_ROOT%\apps\%QGIS_APP%\qtplugins;%OSGEO4W_ROOT%\apps\qt6\plugins;%OSGEO4W_ROOT%\apps\qt5\plugins"
set PYTHONHOME=
rem The venv launcher can fall back to the QGIS python3.exe, so name the venv's packages too.
set "PYTHONPATH=%OSGEO4W_ROOT%\apps\%QGIS_APP%\python;%DANAUS_ROOT%\%DANAUS_VENV%\Lib\site-packages"
if "%QT_QPA_PLATFORM%"=="" set QT_QPA_PLATFORM=offscreen
"%DANAUS_ROOT%\%DANAUS_VENV%\Scripts\python.exe" %*
exit /b %ERRORLEVEL%
