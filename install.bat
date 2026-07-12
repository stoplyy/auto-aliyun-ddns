@echo off
chcp 65001 >nul
title DDNS 安装脚本 — Windows 计划任务
cd /d "%~dp0"

echo ============================================
echo   DDNS 安装脚本 — Windows 计划任务
echo ============================================
echo.

REM ─── 检测 Python ──────────────────────────────────────────
echo [1/6] 检测 Python 环境...
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo ❌ 未找到 python，请先安装 Python 3.8+
    echo    下载地址: https://www.python.org/downloads/
    echo    安装时请勾选 "Add Python to PATH"
    pause
    exit /b 1
)
python --version
echo.

REM ─── 安装依赖 ────────────────────────────────────────────
echo [2/6] 安装 Python 依赖...
pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo ❌ 依赖安装失败
    echo    请尝试: pip install --upgrade pip
    pause
    exit /b 1
)
echo.

REM ─── 检查 .env ────────────────────────────────────────────
echo [3/6] 检查配置文件...
if not exist ".env" (
    echo ⚠ 未找到 .env 文件，正在从 .env.example 创建...
    copy .env.example .env >nul
    echo ⚠ 请编辑 .env 填入阿里云 AccessKey 后重新运行本脚本
    echo    需要配置的项目:
    echo      ALIBABA_CLOUD_ACCESS_KEY_ID     — 阿里云 RAM 子账号 AccessKey ID
    echo      ALIBABA_CLOUD_ACCESS_KEY_SECRET — 阿里云 RAM 子账号 AccessKey Secret
    echo      DOMAIN                          — 域名（如 xxxxxxx.cn）
    echo      RR                              — 主机记录（如 home）
    echo.
    echo   获取方式: https://ram.console.aliyun.com/users
    start notepad.exe .env
    pause
    exit /b 1
)
echo ✓ .env 已存在
echo.

REM ─── 探测验证 ─────────────────────────────────────────────
echo [4/6] 探测验证（检查配置与网络连通性）...
python probe.py
if %ERRORLEVEL% NEQ 0 (
    pause
    exit /b 1
)
echo.

REM ─── 获取脚本绝对路径 ─────────────────────────────────────
set "WATCH_SCRIPT=%~dp0watch.py"
set "TASK_NAME=DDNS-Watch"

REM ─── 注册计划任务（开机自启） ─────────────────────────────
echo [5/6] 注册计划任务（开机自启）...

REM 先删除旧任务（忽略不存在错误）
schtasks /Delete /TN "%TASK_NAME%" /F >nul 2>&1

REM 创建新任务：系统启动时以当前用户身份运行 watch.py
schtasks /Create /TN "%TASK_NAME%" /SC ONSTART /DELAY 0000:30 /TR "python \"%WATCH_SCRIPT%\"" /F /IT /RL HIGHEST
if %ERRORLEVEL% NEQ 0 (
    echo ❌ 计划任务创建失败，请尝试以管理员身份运行
    pause
    exit /b 1
)
echo.

REM ─── 测试运行 ─────────────────────────────────────────────
echo [6/6] 最终验证（执行一次完整 DDNS 检测）...
python watch.py --once
if %ERRORLEVEL% NEQ 0 (
    echo ⚠ 单次检测未通过，请检查日志输出
) else (
    echo ✓ 单次检测通过
)
echo.

echo ============================================
echo   ✅ 安装完成！
echo.
echo   计划任务 "%TASK_NAME%" 已注册
echo   每次开机 30 秒后自动启动轮询守护
echo.
echo   手动管理命令：
echo     schtasks /Run /TN "%TASK_NAME%"      — 立即启动
echo     schtasks /End /TN "%TASK_NAME%"      — 停止
echo     schtasks /Delete /TN "%TASK_NAME%" /F — 卸载
echo ============================================
pause
