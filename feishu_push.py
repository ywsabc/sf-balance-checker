#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
飞书多维表格写入模块

功能：获取 tenant_access_token → 写入飞书多维表格记录

环境变量：
  FEISHU_APP_ID              飞书自建应用 App ID
  FEISHU_APP_SECRET          飞书自建应用 App Secret
  FEISHU_BITABLE_APP_TOKEN   飞书多维表格 Token
  FEISHU_BITABLE_TABLE_ID    飞书多维表格 ID
"""

import os
import re
import time

import requests


REQUEST_TIMEOUT = (10, 30)
MAX_RETRIES = 3
MAX_ATTEMPTS = MAX_RETRIES + 1
CREATE_RECOVERY_CHECKS = 3
RETRY_BACKOFF_SECONDS = 2
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


def _response_json(resp, action):
    """校验 HTTP 状态并解析飞书 JSON 响应。"""
    try:
        resp.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(f"{action}失败: HTTP 请求错误: {e}") from e
    try:
        return resp.json()
    except ValueError as e:
        raise RuntimeError(f"{action}失败: 飞书返回了非 JSON 响应") from e


def _request_with_retry(request_func, action, **kwargs):
    """重试不会造成重复数据的请求，例如获取 Token、查询和更新。"""
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    last_error = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = request_func(**kwargs)
            status_code = getattr(resp, "status_code", None)
            if status_code not in RETRYABLE_STATUS_CODES:
                return resp
            last_error = RuntimeError(f"HTTP {status_code}")
        except requests.RequestException as e:
            last_error = e

        if attempt < MAX_ATTEMPTS:
            delay = RETRY_BACKOFF_SECONDS * attempt
            print(
                f"  {action}暂时失败，准备第 {attempt}/{MAX_RETRIES} 次重试，"
                f"{delay} 秒后重试..."
            )
            time.sleep(delay)

    raise RuntimeError(
        f"{action}失败，已自动重试 {MAX_RETRIES} 次: {last_error}"
    ) from last_error


def _get_tenant_access_token(app_id, app_secret):
    """获取飞书 tenant_access_token"""
    resp = _request_with_retry(
        requests.post,
        "获取 tenant_access_token",
        url="https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": app_id, "app_secret": app_secret},
    )
    data = _response_json(resp, "获取 tenant_access_token")
    if data.get("code") != 0:
        raise RuntimeError(
            f"获取 tenant_access_token 失败: {data.get('msg', '未知错误')}"
        )
    return data["tenant_access_token"]


def _find_record_id(token, app_token, table_id, record_date):
    """查找指定日期的已有记录，用于实现同日幂等写入。"""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", record_date):
        raise ValueError("record_date 必须使用 YYYY-MM-DD 格式")

    url = (
        f"https://open.feishu.cn/open-apis/bitable/v1/apps/"
        f"{app_token}/tables/{table_id}/records"
    )
    headers = {"Authorization": f"Bearer {token}"}
    params = {
        "filter": f'CurrentValue.[日期] = TODATE("{record_date}")',
        "field_names": '["日期"]',
        "page_size": 2,
    }
    resp = _request_with_retry(
        requests.get,
        "查询多维表格记录",
        url=url,
        headers=headers,
        params=params,
    )
    data = _response_json(resp, "查询多维表格记录")
    if data.get("code") != 0:
        raise RuntimeError(f"查询多维表格记录失败: {data}")

    items = data.get("data", {}).get("items", [])
    if len(items) > 1:
        raise RuntimeError(
            f"日期 {record_date} 已存在多条记录，请先在飞书中清理重复项"
        )
    return items[0].get("record_id") if items else None


def _update_record(url, headers, payload, record_id):
    """更新已有记录；PUT 是幂等操作，可以安全重试。"""
    resp = _request_with_retry(
        requests.put,
        "更新多维表格记录",
        url=f"{url}/{record_id}",
        headers=headers,
        json=payload,
    )
    data = _response_json(resp, "更新多维表格记录")
    if data.get("code") != 0:
        raise RuntimeError(f"更新多维表格记录失败: {data}")
    data["_operation"] = "updated"
    return data


def _recover_timed_out_create(
    token, app_token, table_id, record_date, url, headers, payload, error
):
    """
    新增请求超时后不直接再次 POST。

    服务端可能已经写入成功，只是客户端没收到响应。先多次查询当天记录；
    找到后改用幂等 PUT，避免同一天产生重复记录。
    """
    if not record_date:
        raise RuntimeError(
            "新增多维表格记录请求超时；没有日期字段，"
            "为避免重复记录未自动再次新增"
        ) from error

    print("  新增记录请求结果未知，正在查询当天记录以避免重复写入...")
    for attempt in range(1, CREATE_RECOVERY_CHECKS + 1):
        delay = RETRY_BACKOFF_SECONDS * attempt
        time.sleep(delay)
        record_id = _find_record_id(
            token, app_token, table_id, record_date
        )
        if record_id:
            print("  已找到服务端写入的当天记录，改为更新该记录")
            return _update_record(url, headers, payload, record_id)

    raise RuntimeError(
        "新增多维表格记录请求超时，且暂未查询到当天记录；"
        "为避免重复数据未自动再次新增，请稍后重新运行任务"
    ) from error


def write_to_bitable(
    app_id, app_secret, app_token, table_id, fields, record_date=None
):
    """向飞书多维表格新增记录，指定日期时对已有记录执行更新。"""
    if not all([app_id, app_secret, app_token, table_id]):
        raise ValueError("飞书配置不完整，请检查环境变量")

    token = _get_tenant_access_token(app_id, app_secret)
    url = (
        f"https://open.feishu.cn/open-apis/bitable/v1/apps/"
        f"{app_token}/tables/{table_id}/records"
    )
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"fields": fields}

    record_id = None
    if record_date:
        record_id = _find_record_id(
            token, app_token, table_id, record_date
        )

    if record_id:
        return _update_record(url, headers, payload, record_id)

    try:
        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as e:
        return _recover_timed_out_create(
            token,
            app_token,
            table_id,
            record_date,
            url,
            headers,
            payload,
            e,
        )

    data = _response_json(resp, "新增多维表格记录")
    if data.get("code") != 0:
        raise RuntimeError(f"新增多维表格记录失败: {data}")
    data["_operation"] = "created"
    return data


def load_config():
    """从环境变量加载飞书配置"""
    return {
        "app_id": os.environ.get("FEISHU_APP_ID", ""),
        "app_secret": os.environ.get("FEISHU_APP_SECRET", ""),
        "app_token": os.environ.get("FEISHU_BITABLE_APP_TOKEN", ""),
        "table_id": os.environ.get("FEISHU_BITABLE_TABLE_ID", ""),
    }


if __name__ == "__main__":
    cfg = load_config()
    print("当前飞书配置状态:")
    for k, v in cfg.items():
        status = "***已配置***" if v else "(空)"
        print(f"  {k}: {status}")
