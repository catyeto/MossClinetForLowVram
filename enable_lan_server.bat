@echo off
setlocal EnableExtensions
chcp 65001 >nul
title MOSS 服务端局域网开放与防火墙配置工具

:: 检查管理员权限
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [错误] 请右键点击本脚本，选择【以管理员身份运行】！
    pause
    exit /b 1
)

set "ROOT=%~dp0"
cd /d "%ROOT%"

if not exist "start_portable.py" (
    echo [错误] 未在当前目录找到 start_portable.py！
    echo 请将本脚本放入 MOSS-Transcribe-Diarize-Windows-Portable 根目录后重试。
    pause
    exit /b 1
)

:: 查找内置 Python
set "PYTHON_EXE="
for /d %%D in ("%ROOT%runtime\python\cpython-3.12.*-windows-x86_64-none") do (
    if exist "%%~fD\python.exe" set "PYTHON_EXE=%%~fD\python.exe"
)
if not defined PYTHON_EXE set "PYTHON_EXE=python"

echo [1/3] 正在备份并修改 start_portable.py (监听 0.0.0.0:7860)...
copy /y "start_portable.py" "start_portable.py.bak" >nul

"%PYTHON_EXE%" -c "
from pathlib import Path
p = Path('start_portable.py')
text = p.read_text(encoding='utf-8')
text = text.replace('os.environ.get(\"MOSS_HOST\", \"127.0.0.1\")', 'os.environ.get(\"MOSS_HOST\", \"0.0.0.0\")')
text = text.replace('url = f\"http://{host}:{port}\"', 'local_host = \"127.0.0.1\" if host == \"0.0.0.0\" else host\n    url = f\"http://{local_host}:{port}\"')
p.write_text(text, encoding='utf-8')
print('start_portable.py 修改成功！')
"

echo.
echo [2/3] 正在配置 Windows 防火墙放行 TCP 7860 端口...
netsh advfirewall firewall delete rule name="MOSS-Transcribe-Diarize-7860" >nul 2>&1
netsh advfirewall firewall add rule name="MOSS-Transcribe-Diarize-7860" dir=in action=allow protocol=TCP localport=7860 profile=any enable=yes
if %errorLevel% equ 0 (
    echo 防火墙入站规则 [MOSS-Transcribe-Diarize-7860] 添加成功！
) else (
    echo [警告] 防火墙规则添加失败，请手动在防火墙高级设置中放行 TCP 7860 端口。
)

echo.
echo [3/3] 本机当前局域网 IPv4 地址参考（请将此 IP 填入客户端）：
ipconfig | findstr /i "IPv4"

echo.
echo ====================================================================
echo 配置完成！现在可以双击【启动MOSS字幕工具.bat】启动局域网模型服务。
echo ====================================================================
pause