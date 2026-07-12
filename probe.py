#!/usr/bin/env python3
"""
DDNS 安装探测脚本
功能：在安装前全面检查配置和网络连通性，给出明确的修复指引。
被 install.bat / install.sh 调用，exit code 0=通过，非0=失败。
"""

import os
import sys
import traceback

import requests
from dotenv import load_dotenv

# 加载 .env（允许从指定目录加载）
env_dir = os.environ.get("DDNS_PROBE_DIR", os.path.dirname(os.path.abspath(__file__)))
dotenv_path = os.path.join(env_dir, ".env")
load_dotenv(dotenv_path)

PROBE_PASS = True


def fail(category: str, message: str, hint: str = ""):
    global PROBE_PASS
    PROBE_PASS = False
    print(f"❌ [{category}] {message}")
    if hint:
        for line in hint.strip().split("\n"):
            print(f"    {line}")


def ok(category: str, message: str):
    print(f"✓ [{category}] {message}")


def main():
    global PROBE_PASS

    print("")
    print("[4/6] 探测验证（检查配置与网络连通性）...")
    print("")

    # ─── 4a. 检查 AccessKey ────────────────────────────────
    ak_id = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID", "")
    ak_secret = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET", "")

    if not ak_id or ak_id == "your_access_key_id_here":
        fail("配置", "ALIBABA_CLOUD_ACCESS_KEY_ID 未填写或仍为默认值",
             "请在 .env 中填入正确的 AccessKey ID\n"
             "获取方式: https://ram.console.aliyun.com/users")
    else:
        ok("配置", "AccessKey ID 已填写")

    if not ak_secret or ak_secret == "your_access_key_secret_here":
        fail("配置", "ALIBABA_CLOUD_ACCESS_KEY_SECRET 未填写或仍为默认值",
             "请在 .env 中填入正确的 AccessKey Secret")
    else:
        ok("配置", "AccessKey Secret 已填写")

    # ─── 4b. 检查域名配置 ──────────────────────────────────
    domain = os.getenv("DOMAIN", "")
    rr = os.getenv("RR", "")

    if not domain or domain == "xxx.cn":
        fail("配置", "DOMAIN 未修改（仍为 xxx.cn）",
             "请在 .env 中将 DOMAIN 改为你的真实域名（如 xxxxxxx.cn）")
    else:
        ok("配置", f"DOMAIN = {domain}")

    if not rr or rr == "xxx":
        fail("配置", "RR 未修改（仍为 xxx）",
             "请在 .env 中将 RR 改为你的主机记录（如 home）")
    else:
        ok("配置", f"RR = {rr}")

    print("")

    # ─── 4c. 网络连通性测试 ────────────────────────────────
    print("[网络] 测试公网连通性...")
    try:
        r = requests.get("https://www.baidu.com", timeout=8,
                         headers={"User-Agent": "ddns-install/1.0"})
        ok("网络", f"公网可达 (百度 {r.status_code})")
    except requests.RequestException as e:
        fail("网络", f"公网不可达: {e}",
             "请检查网络连接，确保能访问互联网")

    print("")

    # ─── 4d. 阿里云 API 连通性测试 ─────────────────────────
    print("[API] 测试阿里云 DNS API 连通性...")
    try:
        # 动态导入 ddns 模块（确保 .env 已加载）
        sys.path.insert(0, env_dir)
        from ddns import aliyun_api_call

        resp = aliyun_api_call("DescribeDomains", {})
        domains = resp.get("Domains", {}).get("Domain", [])
        names = [d.get("DomainName", "") for d in domains]
        ok("API", "阿里云 DNS API 连通成功")
        if names:
            print(f"      域名列表: {', '.join(names)}")
        else:
            print("      域名列表: （空，请先在阿里云添加域名）")
    except Exception as e:
        fail("API", f"阿里云 DNS API 调用失败: {e}",
             "请检查:\n"
             "  1. AccessKey ID/Secret 是否正确\n"
             "  2. 子账号是否已授权 AliyunDNSFullAccess\n"
             "  3. 域名是否已在阿里云解析")

    print("")

    # ─── 汇总 ──────────────────────────────────────────────
    if PROBE_PASS:
        print("✅ 所有探测通过，配置正确")
        return 0
    else:
        print("❌ 探测未通过，请根据以上提示修复配置后重新运行本脚本")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"❌ 探测脚本异常: {e}")
        traceback.print_exc()
        sys.exit(1)
