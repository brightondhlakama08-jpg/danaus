@echo off
rem Start real QGIS with a throwaway profile, load Danaus, report, quit.
rem Usage: scripts\smoke_qgis.bat output_dir [light|dark]
rem Set DANAUS_SMOKE_PART=plans for the demo project and the AFINA windows instead.
rem Set DANAUS_PLUGIN_DIR to test another copy of the plugin, such as an unpacked zip.
rem Set QGIS_ROOT for another install, such as "C:\Program Files\QGIS 3.44.15".
setlocal
if "%QGIS_ROOT%"=="" set "QGIS_ROOT=C:\Program Files\QGIS 4.0.3"
set "DANAUS_ROOT=%~dp0.."
set "DANAUS_SMOKE_OUT=%~1"
if "%DANAUS_SMOKE_OUT%"=="" set "DANAUS_SMOKE_OUT=%TEMP%\danaus-smoke"
set "PROFILE=%TEMP%\danaus-smoke-profile-%RANDOM%%RANDOM%"
mkdir "%PROFILE%\profiles\default\QGIS"
rem QGIS reads its interface theme before plugins load, so set it in the new profile.
rem The plugin repository is switched off so the plugin manager opens without fetching.
> "%PROFILE%\profiles\default\QGIS\QGIS3.ini" echo [app]
>> "%PROFILE%\profiles\default\QGIS\QGIS3.ini" echo plugin_repositories\QGIS%%20Official%%20Plugin%%20Repository\enabled=false
>> "%PROFILE%\profiles\default\QGIS\QGIS3.ini" echo plugin_installer\checkOnStart=false
set "DANAUS_SMOKE_SCHEME=%~2"
if /i "%~2"=="dark" (
  >> "%PROFILE%\profiles\default\QGIS\QGIS3.ini" echo [UI]
  >> "%PROFILE%\profiles\default\QGIS\QGIS3.ini" echo UITheme=Night Mapping
)
copy /y "%PROFILE%\profiles\default\QGIS\QGIS3.ini" "%PROFILE%\profiles\default\QGIS\QGIS4.ini" >nul
call "%QGIS_ROOT%\bin\o4w_env.bat"
if exist "%QGIS_ROOT%\bin\qt6_env.bat" call "%QGIS_ROOT%\bin\qt6_env.bat"
if exist "%QGIS_ROOT%\bin\qt5_env.bat" if not exist "%QGIS_ROOT%\bin\qt6_env.bat" call "%QGIS_ROOT%\bin\qt5_env.bat"
path %OSGEO4W_ROOT%\apps\qgis-ltr\bin;%OSGEO4W_ROOT%\apps\qgis\bin;%PATH%
rem Only the plugin folder, so other folders in the repository are not read as plugins.
mkdir "%PROFILE%\plugins"
if "%DANAUS_PLUGIN_DIR%"=="" set "DANAUS_PLUGIN_DIR=%DANAUS_ROOT%\danaus"
mklink /J "%PROFILE%\plugins\danaus" "%DANAUS_PLUGIN_DIR%" >nul
set "QGIS_PLUGINPATH=%PROFILE%\plugins"
set "BIN=%OSGEO4W_ROOT%\bin\qgis-bin.exe"
if exist "%OSGEO4W_ROOT%\bin\qgis-ltr-bin.exe" set "BIN=%OSGEO4W_ROOT%\bin\qgis-ltr-bin.exe"
if exist "%OSGEO4W_ROOT%\apps\qgis\bin\qgis.exe" set "BIN=%OSGEO4W_ROOT%\apps\qgis\bin\qgis.exe"
if exist "%OSGEO4W_ROOT%\apps\qgis-ltr\bin\qgis.exe" set "BIN=%OSGEO4W_ROOT%\apps\qgis-ltr\bin\qgis.exe"
"%BIN%" --nologo --noversioncheck --profiles-path "%PROFILE%" --code "%~dp0smoke_qgis.py"
exit /b %ERRORLEVEL%
