#!/usr/bin/env bash
# DDNS 安装脚本 — Linux systemd 服务（基于 .venv）
# 用法: sudo bash install.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="ddns-watch"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
PYTHON_BIN="$(command -v python3 2>/dev/null || command -v python 2>/dev/null)"
VENV_DIR="${SCRIPT_DIR}/.venv"
VENV_PYTHON="${VENV_DIR}/bin/python"

echo "============================================"
echo "  DDNS Installer - Linux systemd"
echo "============================================"
echo ""

# ─── 检测 Python ──────────────────────────────────────────
echo "[1/6] 检测 Python 环境..."
if [ -z "$PYTHON_BIN" ]; then
    echo "[FAIL] 未找到 python3，请先安装 Python 3.8+"
    echo "       Ubuntu/Debian: sudo apt install python3 python3-pip python3-venv"
    exit 1
fi
echo "[OK] $($PYTHON_BIN --version)"
echo ""

# ─── 创建 .venv ───────────────────────────────────────────
echo "[2/6] 创建虚拟环境..."
if [ ! -d "$VENV_DIR" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
    echo "[OK] 虚拟环境已创建: $VENV_DIR"
else
    echo "[OK] 虚拟环境已存在"
fi
echo ""

# ─── 安装依赖 ────────────────────────────────────────────
echo "[3/6] 安装 Python 依赖..."
cd "$SCRIPT_DIR"
"$VENV_PYTHON" -m pip install -r requirements.txt
echo ""

# ─── 检查 .env ────────────────────────────────────────────
echo "[4/6] 检查配置文件..."
if [ ! -f ".env" ]; then
    echo "[WARN] .env 未找到，正在从 .env.example 创建..."
    cp .env.example .env
    echo "[WARN] 请编辑 .env 填入阿里云 AccessKey 后重新运行"
    ${EDITOR:-vi} .env
    exit 1
fi
echo "[OK] .env 已存在"
echo ""

# ─── 卸载旧服务 ────────────────────────────────────────────
echo "[4/6] 卸载旧服务（如有）..."
if systemctl is-active --quiet "$SERVICE_NAME" 2>/dev/null; then
    systemctl stop "$SERVICE_NAME"
    echo "  - 旧服务已停止"
fi
if systemctl is-enabled --quiet "$SERVICE_NAME" 2>/dev/null; then
    systemctl disable "$SERVICE_NAME"
    echo "  - 旧服务已禁用"
fi
if [ -f "$SERVICE_FILE" ]; then
    rm -f "$SERVICE_FILE"
    echo "  - 旧服务文件已删除"
fi
systemctl daemon-reload
echo ""

# ─── 探测验证 ─────────────────────────────────────────────
echo "[5/6] 探测验证（检查配置与网络连通性）..."
cd "$SCRIPT_DIR"
"$VENV_PYTHON" probe.py
echo ""

# ─── 注册 systemd 服务 ────────────────────────────────────
echo "[6/6] 注册 systemd 服务（开机自启）..."

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=DDNS Watch - Aliyun Dynamic DNS
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$SCRIPT_DIR
ExecStart=$VENV_PYTHON $SCRIPT_DIR/watch.py
Restart=on-failure
RestartSec=30
StandardOutput=append:$SCRIPT_DIR/ddns.log
StandardError=append:$SCRIPT_DIR/ddns.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
echo ""

# ─── 最终验证 ─────────────────────────────────────────────
echo "[6/6] 最终验证（执行一次完整 DDNS 检测）..."
cd "$SCRIPT_DIR"
"$VENV_PYTHON" watch.py --once || echo "[WARN] 单次检测未通过，请检查日志输出"
echo ""

# ─── 启动服务 ─────────────────────────────────────────────
echo "启动服务..."
systemctl start "$SERVICE_NAME"
sleep 2

STATUS="$(systemctl is-active "$SERVICE_NAME")"
if [ "$STATUS" = "active" ]; then
    echo "[OK] 服务运行中"
else
    echo "[WARN] 服务状态: $STATUS，请检查: journalctl -u $SERVICE_NAME -n 50"
fi

echo ""
echo "============================================"
echo "  [DONE] Installation complete!"
echo ""
echo "  systemd 服务 \"${SERVICE_NAME}\" 已注册并启动"
echo "  每次开机自动运行轮询守护"
echo ""
echo "  手动管理命令："
echo "    sudo systemctl start ${SERVICE_NAME}    - 启动"
echo "    sudo systemctl stop ${SERVICE_NAME}     - 停止"
echo "    sudo systemctl restart ${SERVICE_NAME}  - 重启"
echo "    sudo systemctl disable ${SERVICE_NAME}  - 关闭开机自启"
echo "    journalctl -u ${SERVICE_NAME} -f        - 查看实时日志"
echo "============================================"
