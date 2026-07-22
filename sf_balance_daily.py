#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
硅基流动余额日报 - 青龙定时脚本

通过 Cookie 抓取 cloud.siliconflow.cn 网页余额，写入飞书多维表格。

环境变量:
  CF_COOKIE                     硅基流动登录 Cookie
  FEISHU_APP_ID                 飞书自建应用 App ID
  FEISHU_APP_SECRET             飞书自建应用 App Secret
  FEISHU_BITABLE_APP_TOKEN      飞书多维表格 Token
  FEISHU_BITABLE_TABLE_ID       飞书多维表格 Table ID
"""

import json
import os
import re
import sys
import time
from datetime import date, datetime, timezone, timedelta
from urllib.parse import urlparse

import requests

from feishu_push import load_config, write_to_bitable

# ── 常量 ──
SILICONFLOW_URL = "https://cloud.siliconflow.cn/"
HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sf_balance_history.json")
HISTORY_MAX_DAYS = 90
CST = timezone(timedelta(hours=8))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)


# ── Cookie 获取 ──
def get_cookie():
    """从环境变量获取 Cookie，并转换为保留域名信息的 CookieJar。"""
    raw = (
        os.environ.get("CF_COOKIE", "").strip()
        or os.environ.get("COOKIE_STR", "").strip()
    )
    if not raw:
        print("ERROR: CF_COOKIE 环境变量未设置（也兼容旧变量 COOKIE_STR）")
        sys.exit(1)

    if raw.lower().startswith("cookie:"):
        raw = raw[len("cookie:"):].strip()

    jar = _parse_cookie_jar(raw)
    if not jar:
        print("ERROR: Cookie 内容格式无效")
        sys.exit(1)
    return jar


def _parse_cookie_jar(raw):
    """兼容 Netscape cookies.txt 和普通 Cookie 请求头格式。"""
    jar = requests.cookies.RequestsCookieJar()
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    netscape_lines = []
    for line in lines:
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        if len(line.split("\t")) >= 7:
            netscape_lines.append(line)

    if netscape_lines:
        for line in netscape_lines:
            domain, _, path, secure, _, name, value = line.split("\t", 6)
            normalized_domain = domain.lstrip(".").lower()
            if not (
                normalized_domain == "siliconflow.cn"
                or normalized_domain.endswith(".siliconflow.cn")
            ):
                continue
            jar.set(
                name,
                value,
                domain=domain,
                path=path or "/",
                secure=secure.upper() == "TRUE",
            )
        return jar

    for part in raw.replace("\r", "").replace("\n", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        if name:
            jar.set(name, value.strip(), domain=".siliconflow.cn", path="/")
    return jar


# ── 网页抓取 ──
def fetch_page(cookie, timeout=15):
    """带 Cookie 请求硅基流动首页"""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    for attempt in range(3):
        try:
            resp = requests.get(
                SILICONFLOW_URL,
                headers=headers,
                cookies=cookie,
                timeout=timeout,
            )
            resp.raise_for_status()
            final_host = (urlparse(resp.url).hostname or "").lower()
            if final_host != "cloud.siliconflow.cn":
                print("ERROR: Cookie 已失效或未登录，网页被重定向到登录站点")
                sys.exit(1)
            return resp.text
        except requests.RequestException as e:
            print(f"  请求失败 (第 {attempt + 1}/3 次): {e}")
            if attempt < 2:
                time.sleep(2)
    print("ERROR: 网页请求失败，请检查网络和 Cookie 是否有效")
    print("  提示: Cookie 可能已过期，请在浏览器重新登录并获取 Cookie")
    sys.exit(1)


# ── 余额解析 ──
def parse_balance(html):
    """
    从 HTML 中提取余额数据。
    三层兜底策略：
      1. 正则提取 subjectInfo JSON
      2. 正则提取 SSR 状态数据
      3. 直接搜索 totalBalance / chargeBalance 字段
    """
    # 第一层：subjectInfo
    m = re.search(r"subjectInfo\s*=\s*(\{.*?\});", html, re.DOTALL)
    if m:
        try:
            data = json.loads(m.group(1))
            if isinstance(data, dict) and "totalBalance" in data:
                total = float(data["totalBalance"])
                charge = float(data.get("chargeBalance", 0))
                gift = float(data.get("balance", 0))
                return {
                    "totalBalance": total,
                    "chargeBalance": charge,
                    "giftBalance": gift,
                }
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            print(f"  subjectInfo 解析失败: {e}")

    # 第二层：独立字段搜索（兜底）
    total = _extract_float(html, r'"totalBalance"\s*:\s*"?([0-9.]+)"?')
    charge = _extract_float(html, r'"chargeBalance"\s*:\s*"?([0-9.]+)"?')
    gift = _extract_float(html, r'"(?:balance|giftBalance)"\s*:\s*"?([0-9.]+)"?')

    if total is not None:
        return {
            "totalBalance": total,
            "chargeBalance": charge if charge is not None else 0.0,
            "giftBalance": gift if gift is not None else 0.0,
        }

    print("ERROR: 无法从页面解析余额数据")
    print(f"  页面大小: {len(html)} 字符（内容已脱敏，不输出 HTML）")
    sys.exit(1)


def _extract_float(html, pattern):
    m = re.search(pattern, html)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return None


# ── 历史记录 ──
def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def update_history(balance_data):
    history = load_history()
    today = datetime.now(CST).date().isoformat()
    history[today] = {
        "totalBalance": balance_data["totalBalance"],
        "chargeBalance": balance_data["chargeBalance"],
        "giftBalance": balance_data["giftBalance"],
        "fetchedAt": datetime.now(CST).isoformat(),
    }
    # 清理超过 90 天的旧数据
    keys = sorted(history.keys())
    if len(keys) > HISTORY_MAX_DAYS:
        for k in keys[:-HISTORY_MAX_DAYS]:
            del history[k]
    save_history(history)
    return history, today


def get_yesterday_balance(history, today):
    yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    record = history.get(yesterday)
    if record is None:
        return None
    return record.get("totalBalance")


def date_to_feishu_timestamp_ms(value):
    """将 YYYY-MM-DD 转换为东八区当天零点的毫秒时间戳。"""
    day = date.fromisoformat(value)
    midnight = datetime(day.year, day.month, day.day, tzinfo=CST)
    return int(midnight.timestamp() * 1000)


# ── 主流程 ──
def main():
    check_web_only = "--check-web" in sys.argv
    print("=" * 45)
    print("  硅基流动余额日报")
    if check_web_only:
        print("  模式: 仅检查网页抓取，不写入历史和飞书")
    print("=" * 45)
    print()

    # 1. 读取环境变量
    print("[1/5] 读取环境变量...")
    cookie = get_cookie()
    feishu_cfg = {} if check_web_only else load_config()
    print(f"  Cookie: {'***已配置***' if cookie else '(空)'}")
    for k, v in feishu_cfg.items():
        print(f"  {k}: {'***已配置***' if v else '(空)'}")

    missing = [k for k, v in feishu_cfg.items() if not v]
    if missing:
        print(f"ERROR: 飞书配置不完整，缺失: {', '.join(missing)}")
        sys.exit(1)

    # 2. 抓取网页
    print()
    print("[2/5] 抓取硅基流动网页...")
    html = fetch_page(cookie)
    print(f"  页面大小: {len(html)} 字符")

    # 3. 解析余额
    print()
    print("[3/5] 解析余额...")
    balance = parse_balance(html)
    print(f"  总余额: {balance['totalBalance']:.2f}")
    print(f"  充值余额: {balance['chargeBalance']:.2f}")
    print(f"  赠送余额: {balance['giftBalance']:.2f}")

    if check_web_only:
        print()
        print("网页余额抓取检查通过；未写入历史记录和飞书")
        return

    # 4. 写入历史
    print()
    print("[4/5] 更新历史记录...")
    history, today_str = update_history(balance)
    yesterday_bal = get_yesterday_balance(history, today_str)
    if yesterday_bal is not None:
        diff = balance["totalBalance"] - yesterday_bal
        print(f"  昨日余额: {yesterday_bal:.2f}")
        print(f"  日变化: {'+' if diff >= 0 else ''}{diff:.2f}")
    print(f"  历史记录已保存 ({len(history)} 天)")

    # 5. 推送飞书
    print()
    print("[5/5] 写入飞书多维表格...")
    now_cst = datetime.now(CST)
    fields = {
        "日期": date_to_feishu_timestamp_ms(today_str),
        "总余额(¥)": balance["totalBalance"],
        "充值余额(¥)": balance["chargeBalance"],
        "赠送余额(¥)": balance["giftBalance"],
        "状态": "normal",
        "抓取时间": now_cst.isoformat(),
    }
    try:
        result = write_to_bitable(
            feishu_cfg["app_id"],
            feishu_cfg["app_secret"],
            feishu_cfg["app_token"],
            feishu_cfg["table_id"],
            fields,
            record_date=today_str,
        )
        operation = result.get("_operation", "written")
        operation_text = "更新" if operation == "updated" else "新增"
        print(f"  飞书多维表格{operation_text}成功")
    except Exception as e:
        print(f"  飞书写入失败: {e}")
        sys.exit(1)

    print()
    print("=" * 45)
    print("  脚本执行完成")
    print("=" * 45)


if __name__ == "__main__":
    main()
