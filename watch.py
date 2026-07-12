#!/usr/bin/env python3
"""
DDNS 轮询守护脚本
功能：按可配置间隔循环执行 DDNS 检测，支持多种探测策略。
用法：python watch.py          # 使用 .env 中的配置
       python watch.py --once  # 只执行一次（等同于 ddns.py）
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime

from dotenv import load_dotenv

from ddns import run_once, log as ddns_log

# ─── 加载配置 ───────────────────────────────────────────────────
load_dotenv()

POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "300"))        # 轮询间隔（秒），默认 5 分钟
POLL_STRATEGY = os.getenv("POLL_STRATEGY", "simple").strip().lower()  # 探测策略
PROBE_TIMEOUT = int(os.getenv("PROBE_TIMEOUT", "10"))          # 探测超时（秒）
PROBE_RETRIES = int(os.getenv("PROBE_RETRIES", "3"))           # 失败重试次数
PROBE_RETRY_DELAY = int(os.getenv("PROBE_RETRY_DELAY", "30"))  # 重试间隔（秒）

# 连续失败降级阈值与降级后的间隔
DEGRADE_THRESHOLD = int(os.getenv("DEGRADE_THRESHOLD", "5"))    # 连续失败多少轮后降级
DEGRADE_INTERVAL = int(os.getenv("DEGRADE_INTERVAL", "3600"))  # 降级后的轮询间隔（秒），默认 1 小时

# ─── 日志 ────────────────────────────────────────────────────────
log = logging.getLogger("watch")


def _probe_connectivity_simple() -> bool:
    """简单探测：尝试访问一个稳定的国内站点，判断网络是否可达。"""
    import requests
    targets = [
        "https://www.baidu.com",
        "https://www.qq.com",
        "https://www.aliyun.com",
    ]
    for url in targets:
        try:
            r = requests.get(url, timeout=PROBE_TIMEOUT,
                             headers={"User-Agent": "ddns-watch/1.0"})
            if r.status_code < 500:
                log.debug(f"网络探测通过: {url} ({r.status_code})")
                return True
        except Exception as e:
            log.debug(f"网络探测失败 {url}: {e}")
    return False


def _probe_connectivity_dns() -> bool:
    """DNS 探测：尝试解析目标域名，判断 DNS 是否正常工作。"""
    import socket
    targets = ["www.baidu.com", "www.qq.com", "xxxxxx.cn"]
    for host in targets:
        try:
            socket.getaddrinfo(host, 80, timeout=PROBE_TIMEOUT)
            log.debug(f"DNS 探测通过: {host}")
            return True
        except Exception as e:
            log.debug(f"DNS 探测失败 {host}: {e}")
    return False


def _probe_connectivity_ping() -> bool:
    """Ping 探测：尝试 ping 一个稳定的国内 IP（百度）。"""
    import subprocess
    try:
        # Windows 下 ping 发 1 个包，超时 3 秒
        result = subprocess.run(
            ["ping", "-n", "1", "-w", str(PROBE_TIMEOUT * 1000), "180.101.50.188"],
            capture_output=True, timeout=PROBE_TIMEOUT + 2, text=True,
        )
        if result.returncode == 0:
            log.debug("Ping 探测通过: 180.101.50.188 (百度)")
            return True
    except Exception as e:
        log.debug(f"Ping 探测失败: {e}")
    return False


def check_connectivity() -> bool:
    """根据配置的探测策略检查网络连通性。"""
    if POLL_STRATEGY == "simple":
        return _probe_connectivity_simple()
    elif POLL_STRATEGY == "dns":
        return _probe_connectivity_dns()
    elif POLL_STRATEGY == "ping":
        return _probe_connectivity_ping()
    elif POLL_STRATEGY == "all":
        # 全部通过才算通
        return all([
            _probe_connectivity_simple(),
            _probe_connectivity_dns(),
            _probe_connectivity_ping(),
        ])
    elif POLL_STRATEGY == "any":
        # 任一通过就算通
        return any([
            _probe_connectivity_simple(),
            _probe_connectivity_dns(),
            _probe_connectivity_ping(),
        ])
    else:
        log.warning(f"未知的探测策略 '{POLL_STRATEGY}'，使用 simple")
        return _probe_connectivity_simple()


def watch_loop():
    """轮询主循环。"""
    log.info(
        f"🔄 DDNS 轮询守护启动\n"
        f"   策略: {POLL_STRATEGY} | 间隔: {POLL_INTERVAL}s\n"
        f"   重试: {PROBE_RETRIES} 次 / 间隔 {PROBE_RETRY_DELAY}s\n"
        f"   探测超时: {PROBE_TIMEOUT}s"
    )

    consecutive_failures = 0

    while True:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log.info(f"── [{now}] 开始一轮检测 ──")

        # 1. 网络连通性探测
        if not check_connectivity():
            log.warning("⏳ 网络不可达，等待下一轮")
            consecutive_failures += 1
            _sleep_or_degrade(consecutive_failures)
            continue

        # 2. 执行 DDNS 检测（带重试）
        success = False
        for attempt in range(1, PROBE_RETRIES + 1):
            log.info(f"DDNS 检测 (第 {attempt}/{PROBE_RETRIES} 次)")
            if run_once():
                success = True
                break
            if attempt < PROBE_RETRIES:
                log.info(f"等待 {PROBE_RETRY_DELAY}s 后重试...")
                time.sleep(PROBE_RETRY_DELAY)

        if success:
            consecutive_failures = 0
        else:
            consecutive_failures += 1
            log.error(f"❌ 本轮 DDNS 检测失败（连续 {consecutive_failures} 轮）")

        # 3. 等待下一轮（失败过多则降级间隔）
        _sleep_or_degrade(consecutive_failures)


def _sleep_or_degrade(consecutive_failures: int):
    """
    等待下一轮。
    连续失败超过 DEGRADE_THRESHOLD 轮后，将轮询间隔降级为 DEGRADE_INTERVAL，
    避免在异常状态下频繁空转，但不会完全退出。
    """
    if consecutive_failures >= DEGRADE_THRESHOLD:
        log.warning(
            f"连续失败 {consecutive_failures} 轮，降级为每 {DEGRADE_INTERVAL}s 轮询一次"
        )
        time.sleep(DEGRADE_INTERVAL)
    else:
        interval = _get_interval()
        log.info(f"等待 {interval}s 后进入下一轮...")
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="DDNS 轮询守护脚本")
    parser.add_argument("--once", action="store_true",
                        help="只执行一次检测（不进入轮询循环）")
    args = parser.parse_args()

    # 参数校验
    if POLL_INTERVAL < 30:
        log.warning(f"POLL_INTERVAL={POLL_INTERVAL}s 过短，自动设为 30s")
        global _poll_interval_override
        _poll_interval_override = 30

    if args.once:
        log.info("--once 模式：执行单次检测")
        run_once()
        return

    watch_loop()


# 用于覆盖 POLL_INTERVAL 的模块级变量
_poll_interval_override = None


def _get_interval():
    global _poll_interval_override
    return _poll_interval_override if _poll_interval_override is not None else POLL_INTERVAL


if __name__ == "__main__":
    main()
