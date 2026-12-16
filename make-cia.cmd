@echo off
rem make-cia DISC_IMAGE [EUROPEAN_DISC_IMAGE] [--single]: your own disc of Skies of Arcadia Legends (USA; ISO, RVZ,
rem GCM, CISO...) made into the installable program and data for the New 3DS in build\cia; with your European disc
rem too, also its languages (French, German, Spanish), in soal-lang.cia. Windows; on Linux and macOS, make-cia.sh.
rem
rem Needs Docker Desktop (docker.com) running, and nothing else: the tools are an image of their own
rem (tools\docker\Dockerfile), built at the first run, and the program is built in a volume of its own
rem (soal-3ds-work), kept for later runs, which make again only what changed. tools\3ds\make_cia.sh does the work;
rem README.md says more.
setlocal
set "repo=%~dp0"
set "repo=%repo:~0,-1%"
if "%~1"=="" goto usage
set "single=0"
set "europe="
if /i "%~2"=="--single" goto second_single
if "%~2"=="" goto arguments
set "europe=%~f2"
if /i not "%~3"=="--single" goto third
set "single=1"
if not "%~4"=="" goto spaces
goto arguments
:third
if not "%~3"=="" goto spaces
goto arguments
:second_single
set "single=1"
if not "%~3"=="" goto spaces
:arguments
set "image=%~f1"
if not defined europe goto first
if not exist "%europe%" goto europe_missing
set "bad=%europe%"
if exist "%europe%\*" goto folder
if /i "%~x2"==".zip" goto archive
if /i "%~x2"==".7z" goto archive
if /i "%~x2"==".rar" goto archive
:first
set "bad=%image%"
if exist "%image%\*" goto folder
if not exist "%image%" goto missing
if /i "%~x1"==".zip" goto archive
if /i "%~x1"==".7z" goto archive
if /i "%~x1"==".rar" goto archive
set "engine=docker"
where docker >nul 2>nul || set "engine=podman"
where %engine% >nul 2>nul || (echo make-cia needs Docker Desktop, docker.com & exit /b 1)
%engine% build --platform linux/amd64 -t soal-3ds-tools "%repo%\tools\docker" || exit /b 1
if defined europe goto languages
%engine% run --rm --platform linux/amd64 -e SOAL_SINGLE=%single% -v "%repo%:/repo" -v "%image%:/disc/image:ro" -v soal-3ds-work:/work soal-3ds-tools
exit /b %errorlevel%
:languages
%engine% run --rm --platform linux/amd64 -e SOAL_SINGLE=%single% -v "%repo%:/repo" -v "%image%:/disc/image:ro" -v "%europe%:/disc/europe:ro" -v soal-3ds-work:/work soal-3ds-tools
exit /b %errorlevel%
:spaces
echo make-cia: put each disc image's path in double quotes: without them a path with spaces is cut at the first one.
goto usage
:europe_missing
echo make-cia: there is no file "%europe%".
echo If it is part of the first image's path, put that path in double quotes.
goto usage
:folder
echo make-cia: "%bad%" is a folder: give the disc image in it.
goto usage
:missing
echo make-cia: there is no file "%image%".
echo Check the name: Windows hides the extension (.rvz, .iso...), and an image in a ZIP must be unpacked first.
goto usage
:archive
echo make-cia: "%bad%" is an archive: unpack it first and give the disc image in it (.rvz, .iso...).
goto usage
:usage
echo usage: make-cia DISC_IMAGE [EUROPEAN_DISC_IMAGE] [--single]
echo for example: .\make-cia.cmd "C:\Users\you\Downloads\Skies of Arcadia Legends (USA).rvz"
echo With your European disc too, for its languages:
echo .\make-cia.cmd "C:\...\Skies of Arcadia Legends (USA).rvz" "C:\...\Skies of Arcadia Legends (Europe).rvz"
echo In File Explorer, right-click the image and choose "Copy as path", then paste it after the command.
exit /b 1
