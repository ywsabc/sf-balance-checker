#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# cron: 0 8 * * *
# name: 硅基流动余额日报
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
import math
import os
import re
import sys
import time
from datetime import date, datetime, timezone, timedelta
from urllib.parse import urlparse

import requests

from feishu_push import load_config, write_to_bitable

# ── 常量 ──
SILICONFLOW_PAGE_URL = "https://cloud.siliconflow.cn/me/expensebill"
SILICONFLOW_FINANCIAL_URL = (
    "https://cloud.siliconflow.cn/"
    "walletd-server/api/v1/subject/profile/peek"
)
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


# ── 网页余额抓取 ──
def fetch_web_balance(cookie, timeout=15):
    """通过余额充值页使用的内部请求读取网页展示的真实余额。"""
    page_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    for attempt in range(3):
        try:
            session = requests.Session()
            session.cookies.update(cookie)

            page_resp = session.get(
                SILICONFLOW_PAGE_URL,
                headers=page_headers,
                timeout=timeout,
            )
            page_resp.raise_for_status()
            final_host = (urlparse(page_resp.url).hostname or "").lower()
            if final_host != "cloud.siliconflow.cn":
                print("ERROR: Cookie 已失效或未登录，网页被重定向到登录站点")
                sys.exit(1)

            subject_id = extract_subject_id(page_resp.text)

            data_resp = session.get(
                SILICONFLOW_FINANCIAL_URL,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json, text/plain, */*",
                    "Content-Type": "application/json",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                    "Referer": SILICONFLOW_PAGE_URL,
                    "X-Subject-Id": subject_id,
                },
                timeout=timeout,
            )
            data_resp.raise_for_status()
            return parse_financial_info(data_resp.json())
        except (requests.RequestException, json.JSONDecodeError, ValueError) as e:
            print(f"  请求失败 (第 {attempt + 1}/3 次): {e}")
            if attempt < 2:
                time.sleep(2)
    print("ERROR: 余额网页数据请求失败，请检查网络和 Cookie 是否有效")
    print("  提示: Cookie 可能已过期，请在浏览器重新登录并获取 Cookie")
    sys.exit(1)


# ── 余额解析 ──
def extract_subject_id(html):
    """从已登录余额页中提取当前账户的 subjectId。"""
    patterns = (
        r'"subjectId"\s*:\s*"([A-Za-z0-9_-]+)"',
        r'\\"subjectId\\"\s*:\s*\\"([A-Za-z0-9_-]+)\\"',
        r'prefill_subject_id=([A-Za-z0-9_-]+)',
    )
    for pattern in patterns:
        match = re.search(pattern, html)
        if match:
            return match.group(1)
    raise ValueError("余额页中未找到当前账户 subjectId")


def parse_financial_info(payload):
    """只解析余额页实际使用的 data.financialInfo 字段。"""
    if not isinstance(payload, dict):
        raise ValueError("网页余额响应不是 JSON 对象")

    data = payload.get("data")
    financial = data.get("financialInfo") if isinstance(data, dict) else None
    if not isinstance(financial, dict) or "balance" not in financial:
        raise ValueError("网页余额响应缺少 data.financialInfo.balance")

    balance = _server_amount_to_display(financial["balance"])
    remaining_credit_line = _server_amount_to_display(
        financial.get("remainingCreditLine") or 0
    )
    values = (balance, remaining_credit_line)
    if not all(math.isfinite(value) and value >= 0 for value in values):
        raise ValueError("余额和剩余可透支额度必须是非负有限数")
    return {
        "balance": balance,
        "remainingCreditLine": remaining_credit_line,
    }


def _server_amount_to_display(raw_amount, decimal_places=4):
    """复刻网页金额格式：后 12 位为小数，显示时截取 4 位。"""
    if isinstance(raw_amount, bool):
        raise ValueError("网页余额最小单位格式无效")
    text = str(raw_amount)
    if not re.fullmatch(r"-?\d+", text):
        raise ValueError("网页余额最小单位格式无效")

    negative = text.startswith("-")
    if negative:
        raise ValueError("网页余额最小单位不能为负数")
    digits = text[1:] if negative else text
    padded = digits.zfill(13)
    whole = (padded[:-12] or "0").lstrip("0") or "0"
    fraction = padded[-12:][:decimal_places].ljust(decimal_places, "0")
    display = f"{whole}.{fraction}" if decimal_places else whole
    value = float(display)
    return value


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
        "balance": balance_data["balance"],
        "remainingCreditLine": balance_data["remainingCreditLine"],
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
    # 兼容旧版历史文件。
    return record.get("balance", record.get("totalBalance"))


def date_to_feishu_timestamp_ms(value):
    """将 YYYY-MM-DD 转换为东八区当天零点的毫秒时间戳。"""
    day = date.fromisoformat(value)
    midnight = datetime(day.year, day.month, day.day, tzinfo=CST)
    return int(midnight.timestamp() * 1000)


# ── 主流程 ──
def main():
    explicit_check_web = "--check-web" in sys.argv
    configured_feishu = {} if explicit_check_web else load_config()
    has_any_feishu_config = any(configured_feishu.values())
    check_web_only = explicit_check_web or not has_any_feishu_config
    feishu_cfg = {} if check_web_only else configured_feishu

    print("=" * 45)
    print("  硅基流动余额日报")
    if check_web_only:
        if explicit_check_web:
            print("  模式: 仅检查网页抓取，不写入历史和飞书")
        else:
            print("  模式: 未配置飞书，自动仅检查网页余额")
    print("=" * 45)
    print()

    # 1. 读取环境变量
    print("[1/5] 读取环境变量...")
    cookie = get_cookie()
    print(f"  Cookie: {'***已配置***' if cookie else '(空)'}")
    for k, v in feishu_cfg.items():
        print(f"  {k}: {'***已配置***' if v else '(空)'}")

    missing = [k for k, v in feishu_cfg.items() if not v]
    if missing:
        print(f"ERROR: 飞书配置不完整，缺失: {', '.join(missing)}")
        sys.exit(1)

    # 2. 验证网页登录并读取余额页数据
    print()
    print("[2/5] 验证登录并读取余额充值页...")
    balance = fetch_web_balance(cookie)

    # 3. 输出网页展示的真实余额
    print()
    print("[3/5] 网页余额...")
    print(f"  余额: {balance['balance']:.4f}")
    print(f"  剩余可透支额度: {balance['remainingCreditLine']:.4f}")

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
        diff = balance["balance"] - yesterday_bal
        print(f"  昨日余额: {yesterday_bal:.4f}")
        print(f"  日变化: {'+' if diff >= 0 else ''}{diff:.4f}")
    print(f"  历史记录已保存 ({len(history)} 天)")

    # 5. 推送飞书
    print()
    print("[5/5] 写入飞书多维表格...")
    now_cst = datetime.now(CST)
    fields = {
        "日期": date_to_feishu_timestamp_ms(today_str),
        "余额(¥)": balance["balance"],
        "剩余可透支额度(¥)": balance["remainingCreditLine"],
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
