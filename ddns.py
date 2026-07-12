#!/usr/bin/env python3
"""
阿里云 DDNS 脚本
功能：检测本机出网 IP，与阿里云 DNS A 记录比对，不一致则自动更新。
目标：将 home.xxxxxx.cn 始终指向家中电脑的公网 IP。
安全：若出网 IP 归属非中国大陆（如 VPN），自动跳过更新。

使用方式：
  1. 复制 .env.example 为 .env，填入阿里云 AccessKey 等信息
  2. pip install -r requirements.txt
  3. python ddns.py

定时运行（Windows 任务计划程序 / Linux crontab）：
  建议每 5~10 分钟执行一次。
"""

import hashlib
import hmac
import json
import logging
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv

# ─── 切换到脚本所在目录 ─────────────────────────────────────
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# ─── 加载配置 ───────────────────────────────────────────────────
load_dotenv()

ACCESS_KEY_ID = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID", "")
ACCESS_KEY_SECRET = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET", "")
DOMAIN = os.getenv("DOMAIN", "xxxxxx.cn")
RR = os.getenv("RR", "home")
RECORD_TYPE = os.getenv("RECORD_TYPE", "A")
TTL = int(os.getenv("TTL", "600"))
FILTER_FOREIGN_IP = os.getenv("FILTER_FOREIGN_IP", "true").strip().lower() in ("true", "1", "yes")
FULL_DOMAIN = f"{RR}.{DOMAIN}".strip(".")

# ─── 日志 ────────────────────────────────────────────────────────
_log_formatter = logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# 控制台 Handler（pythonw.exe 无控制台时静默跳过）
_console_handler = logging.StreamHandler(sys.stdout)
_console_handler.setFormatter(_log_formatter)

logging.basicConfig(level=logging.INFO, handlers=[_console_handler])
log = logging.getLogger("ddns")

# ─── 常量 ────────────────────────────────────────────────────────
ALIYUN_API_ENDPOINT = "https://alidns.aliyuncs.com"
API_VERSION = "2015-01-09"
SIGNATURE_METHOD = "HMAC-SHA1"
SIGNATURE_VERSION = "1.0"

# 多个出网 IP 检测服务，按顺序尝试（带请求超时）
IP_DETECT_SERVICES: list[dict] = [
    {"url": "https://api.ipify.org", "key": "text"},
    {"url": "https://ifconfig.me/ip", "key": "text"},
    {"url": "https://icanhazip.com", "key": "text"},
    {"url": "https://api.ip.sb/ip", "key": "text"},
    {"url": "https://httpbin.org/ip", "key": "json", "field": "origin"},
]

# IP 归属地检测服务（用于判断是否为国内 IP，防止 VPN 出口 IP 被写入 DNS）
GEOIP_SERVICE = "http://ip-api.com/json/{ip}?fields=countryCode"


# ─── 签名工具 ────────────────────────────────────────────────────
def _percent_encode(s: str) -> str:
    """RFC 3986 百分号编码，保留 ~ 不编码。"""
    import urllib.parse
    return urllib.parse.quote(str(s), safe="~")


def _build_signature(params: dict, secret: str, method: str = "GET") -> str:
    """构造阿里云 POP API HMAC-SHA1 签名（V1）。"""
    # 1. 排序 & 编码
    sorted_keys = sorted(params.keys())
    canonicalized = "&".join(
        f"{_percent_encode(k)}={_percent_encode(params[k])}"
        for k in sorted_keys
    )
    # 2. StringToSign
    string_to_sign = f"{method}&{_percent_encode('/')}&{_percent_encode(canonicalized)}"
    # 3. HMAC-SHA1 签名
    key = (secret + "&").encode("utf-8")
    digest = hmac.new(key, string_to_sign.encode("utf-8"), hashlib.sha1).digest()
    import base64
    return base64.b64encode(digest).decode("utf-8")


def aliyun_api_call(action: str, extra_params: Optional[dict] = None) -> dict:
    """调用阿里云 DNS API，返回解析后的 JSON 响应。"""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    nonce = str(uuid.uuid4())

    params = {
        "Format": "JSON",
        "Version": API_VERSION,
        "AccessKeyId": ACCESS_KEY_ID,
        "SignatureMethod": SIGNATURE_METHOD,
        "SignatureVersion": SIGNATURE_VERSION,
        "SignatureNonce": nonce,
        "Timestamp": timestamp,
        "Action": action,
    }
    if extra_params:
        params.update(extra_params)

    params["Signature"] = _build_signature(params, ACCESS_KEY_SECRET)

    resp = requests.get(ALIYUN_API_ENDPOINT, params=params, timeout=15)
    resp.raise_for_status()
    body = resp.json()

    if "Code" in body and body["Code"] != "":
        raise RuntimeError(
            f"API 错误: {body.get('Code')} - {body.get('Message', 'Unknown')}"
        )
    return body


# ─── 公网 IP 检测 ────────────────────────────────────────────────
def get_public_ip() -> str:
    """通过多个公共服务检测本机出网公网 IP，返回第一个成功的结果。"""
    for svc in IP_DETECT_SERVICES:
        try:
            r = requests.get(svc["url"], timeout=10, headers={
                "User-Agent": "curl/8.0"
            })
            r.raise_for_status()
            if svc["key"] == "text":
                ip = r.text.strip()
            else:
                ip = r.json()[svc["field"]].strip()
            # 简单校验是否为合法 IPv4
            parts = ip.split(".")
            if len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
                log.info(f"获取公网 IP 成功: {ip}（来源: {svc['url']}）")
                return ip
            else:
                log.warning(f"IP 格式异常（{svc['url']} 返回: {ip}），尝试下一个源...")
        except Exception as e:
            log.warning(f"从 {svc['url']} 获取 IP 失败: {e}")
    raise RuntimeError("所有公网 IP 检测服务均不可用，请检查网络连接")


# ─── IP 归属地检测 ──────────────────────────────────────────────
def is_china_ip(ip: str) -> bool:
    """判断 IP 是否归属中国（用于防止 VPN 出口 IP 被写入 DNS 记录）。"""
    # 内网/回环地址直接视为国内
    if ip.startswith(("10.", "172.16.", "192.168.", "127.")):
        return True
    try:
        r = requests.get(
            GEOIP_SERVICE.format(ip=ip),
            timeout=8,
            headers={"User-Agent": "ddns/1.0"},
        )
        r.raise_for_status()
        data = r.json()
        country_code = data.get("countryCode", "")
        is_cn = country_code == "CN"
        if is_cn:
            log.info(f"IP {ip} 归属中国，允许更新")
        else:
            log.warning(f"IP {ip} 归属 {country_code or '未知'}（非中国），疑似 VPN，跳过更新")
        return is_cn
    except Exception as e:
        log.error(f"查询 IP 归属地失败: {e}，为安全起见跳过本次更新")
        return False


# ─── DNS 查询 ────────────────────────────────────────────────────
def describe_domain_records() -> list[dict]:
    """查询指定域名和 RR 的解析记录。"""
    resp = aliyun_api_call("DescribeDomainRecords", {
        "DomainName": DOMAIN,
        "RRKeyWord": RR,
        "TypeKeyWord": RECORD_TYPE,
    })
    records = resp.get("DomainRecords", {}).get("Record", [])
    # 精确匹配 RR
    return [r for r in records if r.get("RR") == RR and r.get("Type") == RECORD_TYPE]


def update_domain_record(record_id: str, ip: str) -> None:
    """更新已有的解析记录。"""
    resp = aliyun_api_call("UpdateDomainRecord", {
        "RecordId": record_id,
        "RR": RR,
        "Type": RECORD_TYPE,
        "Value": ip,
        "TTL": TTL,
    })
    log.info(f"✅ 已更新记录 {record_id}: {FULL_DOMAIN} → {ip}")


def add_domain_record(ip: str) -> None:
    """新增解析记录。"""
    resp = aliyun_api_call("AddDomainRecord", {
        "DomainName": DOMAIN,
        "RR": RR,
        "Type": RECORD_TYPE,
        "Value": ip,
        "TTL": TTL,
    })
    record_id = resp.get("RecordId", "?")
    log.info(f"✅ 已新增记录 {record_id}: {FULL_DOMAIN} → {ip}")


# ─── 主逻辑 ──────────────────────────────────────────────────────
def run_once() -> Optional[bool]:
    """
    执行一次 DDNS 检测与更新。
    返回:
      True   = 已更新或无需更新（正常）
      False  = 执行出错
      None   = 被跳过（如 VPN 过滤）
    """
    try:
        # 1. 获取本机出网 IP
        current_ip = get_public_ip()

        # 2. 检查是否为国内 IP（可通过 FILTER_FOREIGN_IP=false 关闭）
        if FILTER_FOREIGN_IP and not is_china_ip(current_ip):
            log.warning("⏭ 出网 IP 非中国大陆，跳过 DNS 更新（可能正处于 VPN 状态）")
            return None

        # 3. 查询阿里云 DNS 现有记录
        records = describe_domain_records()

        if not records:
            # 3a. 无记录 → 新增
            log.info(f"📝 新增记录: {FULL_DOMAIN} → {current_ip}")
            add_domain_record(current_ip)
            return True
        else:
            # 3b. 有记录 → 比对 & 更新
            record = records[0]
            existing_ip = record.get("Value", "")
            record_id = record.get("RecordId", "")

            if existing_ip == current_ip:
                return True  # 无变化，静默通过
            else:
                log.info(f"🔄 更新记录: {FULL_DOMAIN} {existing_ip} → {current_ip}")
                update_domain_record(record_id, current_ip)
                return True

    except Exception as e:
        log.error(f"执行失败: {e}")
        return False


def main():
    # 参数校验
    errors = []
    if not ACCESS_KEY_ID or ACCESS_KEY_ID == "your_access_key_id_here":
        errors.append("请在 .env 中设置 ALIBABA_CLOUD_ACCESS_KEY_ID")
    if not ACCESS_KEY_SECRET or ACCESS_KEY_SECRET == "your_access_key_secret_here":
        errors.append("请在 .env 中设置 ALIBABA_CLOUD_ACCESS_KEY_SECRET")
    if errors:
        log.error("\n".join(errors))
        sys.exit(1)

    log.info(f"DDNS 启动 — 目标: {FULL_DOMAIN}")
    run_once()


if __name__ == "__main__":
    main()
