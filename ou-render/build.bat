@echo off
chcp 65001 >nul
rem OpenUtau 렌더러(OuRender.exe)를 빌드한다 → %USERPROFILE%\tools\ou-render
rem 필요: OpenUtau 소스(%USERPROFILE%\tools\OpenUtau-src), .NET 10 SDK(%USERPROFILE%\tools\dotnet10 또는 PATH 의 dotnet)
cd /d "%~dp0"
set SRC=%USERPROFILE%\tools\OpenUtau-src
if not exist "%SRC%\OpenUtau.Core" (
  echo OpenUtau 소스를 받는 중...
  git clone --depth 1 https://github.com/openutau/OpenUtau.git "%SRC%" || goto :fail
)
set DOTNET=%USERPROFILE%\tools\dotnet10\dotnet.exe
if not exist "%DOTNET%" (
  echo .NET 10 SDK 를 %USERPROFILE%\tools\dotnet10 에 설치하는 중...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "iwr https://dot.net/v1/dotnet-install.ps1 -OutFile $env:TEMP\dotnet-install.ps1; & $env:TEMP\dotnet-install.ps1 -Channel 10.0 -InstallDir $env:USERPROFILE\tools\dotnet10 -NoPath" || goto :fail
)
set DOTNET_ROOT=%USERPROFILE%\tools\dotnet10
set DOTNET_CLI_TELEMETRY_OPTOUT=1
"%DOTNET%" build -c Release -o "%USERPROFILE%\tools\ou-render" || goto :fail
echo.
echo 끝: %USERPROFILE%\tools\ou-render\OuRender.exe
pause
exit /b 0
:fail
echo 빌드하지 못했어요.
pause
exit /b 1
