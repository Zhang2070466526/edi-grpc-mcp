@echo off
rem ===== EDI gRPC MCP - REMOTE mode, all interfaces =====
title EDI gRPC MCP - remote

rem 从同目录 .env 读 MCP_PORT（exe 也读它，这里只为 echo 显示真实端口；读不到用默认 50026）
set "MCP_PORT=50026"
if exist "%~dp0.env" for /f "usebackq tokens=2 delims==" %%v in (`findstr /b "MCP_PORT=" "%~dp0.env"`) do set "MCP_PORT=%%v"

rem Detect the first IPv4 address (works regardless of Windows locale)
set "IP="
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do if not defined IP set "IP=%%a"
set "IP=%IP: =%"
if not defined IP set "IP=THIS-MACHINE-IP"

echo ====================================================
echo   EDI gRPC MCP  -  REMOTE mode
echo   Started : %date% %time%
echo.
echo   Listen : 0.0.0.0:%MCP_PORT%   all interfaces
echo   MCP    : http://%IP%:%MCP_PORT%/mcp
echo   UI     : http://%IP%:%MCP_PORT%/ui
echo.
echo   Whitelist disabled - remote clients cannot be identified.
echo   Close this window or press Ctrl+C to stop.
echo ====================================================
echo.
edi_mcp_server.exe --host 0.0.0.0
if errorlevel 1 pause
