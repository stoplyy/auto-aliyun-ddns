#!/usr/bin/env bash
# DDNS 安装脚本 — Linux systemd 服务
# 用法: sudo bash install.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="ddns-watch"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
PYTHON_BIN="$(command -v python3 2>/dev/null || command -v python 2>/dev/null)"

echo "============================================"
echo "  DDNS 安装脚本 — Linux systemd"
echo "============================================"
echo ""

# ─── 检测 Python ──────────────────────────────────────────
echo "[1/6] 检测 Python 环境..."
if [ -z "$PYTHON_BIN" ]; then
    echo "❌ 未找到 python3，请先安装 Python 3.8+"
    echo "   Ubuntu/Debian: sudo apt install python3 python3-pip"
    echo "   CentOS/RHEL:   sudo yum install python3 python3-pip"
    exit 1
fi
echo "✓ $($PYTHON_BIN --version)"
echo ""

# ─── 安装依赖 ────────────────────────────────────────────
echo "[2/6] 安装 Python 依赖..."
cd "$SCRIPT_DIR"
"$PYTHON_BIN" -m pip install -r requirements.txt
echo ""

# ─── 检查 .env ────────────────────────────────────────────
echo "[3/6] 检查配置文件..."
if [ ! -f ".env" ]; then
    echo "⚠ 未找到 .env 文件，正在从 .env.example 创建..."
    cp .env.example .env
    echo "⚠ 请编辑 .env 填入阿里云 AccessKey 后重新运行本脚本"
    echo "    需要配置的项目:"
    echo "      ALIBABA_CLOUD_ACCESS_KEY_ID     — 阿里云 RAM 子账号 AccessKey ID"
    echo "      ALIBABA_CLOUD_ACCESS_KEY_SECRET — 阿里云 RAM 子账号 AccessKey Secret"
    echo "      DOMAIN                          — 域名（如 xxxxxxx.cn）"
    echo "      RR                              — 主机记录（如 home）"
    echo ""
    echo "   获取方式: https://ram.console.aliyun.com/users"
    ${EDITOR:-vi} .env
    exit 1
fi
echo "✓ .env 已存在"
echo ""

# ─── 探测验证 ─────────────────────────────────────────────
echo "[4/6] 探测验证（检查配置与网络连通性）..."
cd "$SCRIPT_DIR"
"$PYTHON_BIN" probe.py
if [ $? -ne 0 ]; then
    exit 1
fi
echo ""

# ─── 注册 systemd 服务 ────────────────────────────────────
echo "[5/6] 注册 systemd 服务（开机自启）..."

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=DDNS Watch - Aliyun Dynamic DNS
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$SCRIPT_DIR
ExecStart=$PYTHON_BIN $SCRIPT_DIR/watch.py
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
"$PYTHON_BIN" watch.py --once || echo "⚠ 单次检测未通过，请检查日志输出"
echo ""

# ─── 启动服务 ─────────────────────────────────────────────
echo "启动服务..."
systemctl start "$SERVICE_NAME"
sleep 2

STATUS="$(systemctl is-active "$SERVICE_NAME")"
if [ "$STATUS" = "active" ]; then
    echo "✓ 服务运行中"
else
    echo "⚠ 服务状态: $STATUS，请检查: journalctl -u $SERVICE_NAME -n 50"
fi

echo ""
echo "============================================"
echo "  ✅ 安装完成！"
echo ""
echo "  systemd 服务 \"${SERVICE_NAME}\" 已注册并启动"
echo "  每次开机自动运行轮询守护"
echo ""
echo "  手动管理命令："
echo "    sudo systemctl start ${SERVICE_NAME}    — 启动"
echo "    sudo systemctl stop ${SERVICE_NAME}     — 停止"
echo "    sudo systemctl restart ${SERVICE_NAME}  — 重启"
echo "    sudo systemctl disable ${SERVICE_NAME}  — 关闭开机自启"
echo "    journalctl -u ${SERVICE_NAME} -f        — 查看实时日志"
echo "============================================"
