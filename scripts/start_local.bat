@echo off
rem ===== EDI gRPC MCP - LOCAL mode, this machine only =====
title EDI gRPC MCP - local

rem 从同目录 .env 读 MCP_PORT（exe 也读它，这里只为 echo 显示真实端口；读不到用默认 50026）
set "MCP_PORT=50026"
if exist "%~dp0.env" for /f "usebackq tokens=2 delims==" %%v in (`findstr /b "MCP_PORT=" "%~dp0.env"`) do set "MCP_PORT=%%v"

echo ====================================================
echo   EDI gRPC MCP  -  LOCAL mode
echo   Started : %date% %time%
echo.
echo   Listen : 127.0.0.1:%MCP_PORT%   this machine only
echo   MCP    : http://127.0.0.1:%MCP_PORT%/mcp
echo   UI     : http://127.0.0.1:%MCP_PORT%/ui
echo.
echo   Close this window or press Ctrl+C to stop.
echo ====================================================
echo.
edi_mcp_server.exe --host 127.0.0.1
if errorlevel 1 pause
