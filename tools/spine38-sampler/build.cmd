@echo off
rem Build spine38-sampler.jar (only our class; the Spine 3.8 runtime is linked from the user's Viewer jar at run time).
rem Usage: build.cmd <path\to\skeletonViewer-3.8.99.jar>   (needs JDK 9+ javac/jar on PATH or JAVA_HOME)
setlocal
set VIEWER=%~1
if "%VIEWER%"=="" set VIEWER=%C2S_SKELETON_VIEWER%
if "%VIEWER%"=="" (echo Usage: build.cmd ^<skeletonViewer-3.8.99.jar^>  or set C2S_SKELETON_VIEWER & exit /b 2)
if not exist "%VIEWER%" (echo Viewer jar not found: %VIEWER% & exit /b 2)
set BIN=javac
if not "%JAVA_HOME%"=="" set BIN="%JAVA_HOME%\bin\javac"
set JAR=jar
if not "%JAVA_HOME%"=="" set JAR="%JAVA_HOME%\bin\jar"
set OUT=%~dp0build
if exist "%OUT%" rmdir /s /q "%OUT%"
mkdir "%OUT%"
%BIN% --release 8 -encoding UTF-8 -cp "%VIEWER%" -d "%OUT%" "%~dp0Sampler.java" || exit /b 1
%JAR% cf "%~dp0..\..\src\character_to_spine\tools\spine38-sampler.jar" -C "%OUT%" . || exit /b 1
rmdir /s /q "%OUT%"
echo built src\character_to_spine\tools\spine38-sampler.jar
