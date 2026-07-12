# DDNS — 阿里云动态域名解析

将 `home.xxxxxx.cn` 自动指向家中电脑的公网 IP。

## 工作原理

```
┌─────────────┐     ┌──────────────────┐     ┌──────────────┐
│  本机电脑    │ ──► │  公网 IP 检测服务  │ ──► │  阿里云 DNS   │
│  (ddns.py)  │     │  (ipify/ifconfig) │     │  (alidns)    │
└─────────────┘     └──────────────────┘     └──────────────┘
       │                                            │
       │  ① 获取本机出网 IP                           │
       │  ② 查询 home.xxxxxx.cn 的 A 记录           │
       │  ③ 比对，不同则调用 UpdateDomainRecord       │
       └────────────────────────────────────────────┘
```

## 前置条件

1. 域名在阿里云解析（或已转入阿里云 DNS）
2. TP-Link 路由器已做端口映射（虚拟主机），将外网端口指向内网目标机器
3. 电脑有 Python 3.8+

## 快速开始

```powershell
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置凭据
copy .env.example .env
# 编辑 .env，填入阿里云 AccessKey ID 和 Secret

# 3. 运行（二选一）
python ddns.py          # 单次检测
python watch.py         # 轮询守护（按 POLL_INTERVAL 间隔持续检测）
python watch.py --once  # 轮询脚本的单次模式
```

## 轮询守护

`watch.py` 是带网络探测的轮询守护脚本，适合长期运行：

```powershell
python watch.py
```

特性：

- **可配置轮询间隔**（`.env` 中 `POLL_INTERVAL`，默认 300 秒）
- **多种探测策略**：`simple`（HTTP）/ `dns` / `ping` / `all` / `any`
- **失败重试**：DDNS 检测失败后自动重试（`PROBE_RETRIES` 次）
- **连续失败保护**：连续 10 轮失败自动退出，防止无限空转
- **`--once` 参数**：可像 `ddns.py` 一样单次执行

### 探测策略说明

| 策略       | 方式                      | 适用场景       |
| ---------- | ------------------------- | -------------- |
| `simple` | HTTP 请求 baidu/qq/aliyun | 通用，默认     |
| `dns`    | 解析域名                  | DNS 异常时跳过 |
| `ping`   | ICMP ping 百度 IP         | 网络层连通性   |
| `all`    | 以上全部通过才算通        | 严格模式       |
| `any`    | 任一通过就算通            | 宽松模式       |

## 获取阿里云 AccessKey

1. 登录 [RAM 访问控制](https://ram.console.aliyun.com/users)
2. 创建子用户 → 勾选「OpenAPI 调用访问」
3. 授权策略：`AliyunDNSFullAccess`（建议最小权限，仅 DNS 管理）
4. 保存 AccessKey ID 和 Secret

## 安装为系统服务

每个平台提供一键安装脚本，自动完成：检测环境 → 安装依赖 → 注册开机自启 → 测试运行。

### Windows

以**管理员身份**打开 PowerShell，执行：

```powershell
.\install.bat
```

脚本会自动：
1. 检测 Python 环境
2. 安装 pip 依赖
3. 检查 `.env` 配置（不存在则从模板创建）
4. 注册计划任务 `DDNS-Watch`，**开机 30 秒后自动启动**轮询守护
5. 执行一次单次检测验证配置

### Linux

```bash
sudo bash install.sh
```

脚本会自动：
1. 检测 Python 环境
2. 安装 pip 依赖
3. 检查 `.env` 配置
4. 注册 systemd 服务 `ddns-watch`，**开机自启**
5. 启动服务并验证运行状态

### 手动管理

| 操作 | Windows | Linux |
|------|---------|-------|
| 启动 | `schtasks /Run /TN "DDNS-Watch"` | `sudo systemctl start ddns-watch` |
| 停止 | `schtasks /End /TN "DDNS-Watch"` | `sudo systemctl stop ddns-watch` |
| 重启 | — | `sudo systemctl restart ddns-watch` |
| 卸载 | `schtasks /Delete /TN "DDNS-Watch" /F` | `sudo systemctl disable --now ddns-watch` |
| 日志 | 查看终端输出 | `journalctl -u ddns-watch -f` |

## 文件说明

| 文件                 | 说明                           |
| -------------------- | ------------------------------ |
| `ddns.py`          | 核心 DDNS 检测模块（可被导入） |
| `watch.py`         | 轮询守护脚本                   |
| `requirements.txt` | Python 依赖                    |
| `.env`             | 配置文件（不入 git）           |
| `.env.example`     | 配置模板                       |
| `run.bat`          | Windows 一键运行批处理         |
