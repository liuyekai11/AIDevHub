@echo off chcp 65001 >nul 2>&1 & chcp 936 >nul 2>&1
REM =====================================================================
REM  AI Dev Hub launcher -- double-click to start the desktop program.
REM
REM  Saved as UTF-8 WITH BOM and CRLF line endings.
REM  These four lines are one line for cmd: the BOM makes cmd parse line 1
REM  as OEM text, so only the tail starting at "chcp 65001" ever runs on
REM  double-click. The first chcp makes the console UTF-8 before the rest
REM  of the file is parsed -- that is what renders the Chinese text
REM  correctly; the second restores the system code page for cmd and for
REM  Python's own console messages.
REM =====================================================================
setlocal EnableExtensions

REM --- 1. Work from the folder that contains this BAT file -------------
cd /d "%~dp0"
if errorlevel 1 (
    echo [ERROR] Cannot switch to the project folder: %~dp0
    echo         Make sure the BAT file sits in the project root.
    goto end
)

set "AIDH_PROJECT_DIR=%~dp0"
set "AIDH_PYTHON=%AIDH_PROJECT_DIR%.venv\Scripts\python.exe"
set "AIDH_ENTRY=%AIDH_PROJECT_DIR%app\main.py"
set "AIDH_EXIT=0"

REM --- 2. Pre-flight checks --------------------------------------------
if not exist "%AIDH_PYTHON%" goto no_venv
if not exist "%AIDH_ENTRY%" goto no_entry

echo 正在启动 AI Dev Hub...
echo   项目目录：%AIDH_PROJECT_DIR%
echo   Python：%AIDH_PYTHON%
echo.

"%AIDH_PYTHON%" -m app.main
set "AIDH_EXIT=%ERRORLEVEL%"
echo.
if not "%AIDH_EXIT%"=="0" goto failed
echo AI Dev Hub 已正常退出。
goto end

:failed
echo [错误] AI Dev Hub 异常退出，退出代码：%AIDH_EXIT%
echo         请查看上方错误信息，或日志文件：%AIDH_PROJECT_DIR%logs\ai_dev_hub.log
goto end

:no_venv
echo [错误] 找不到项目虚拟环境：
echo         %AIDH_PYTHON%
echo         请先在项目根目录创建虚拟环境并安装依赖：
echo             py -3.12 -m venv .venv
echo             .venv\Scripts\python.exe -m pip install -r requirements.txt
set "AIDH_EXIT=1"
goto end

:no_entry
echo [错误] 找不到程序启动文件：
echo         %AIDH_ENTRY%
echo         请确认本 BAT 文件位于项目根目录，即包含 app 子文件夹的位置。
set "AIDH_EXIT=1"

:end
echo.
pause
exit /b %AIDH_EXIT%
