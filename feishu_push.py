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

import requests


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


def _get_tenant_access_token(app_id, app_secret):
    """获取飞书 tenant_access_token"""
    resp = requests.post(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": app_id, "app_secret": app_secret},
        timeout=10,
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
    resp = requests.get(url, headers=headers, params=params, timeout=10)
    data = _response_json(resp, "查询多维表格记录")
    if data.get("code") != 0:
        raise RuntimeError(f"查询多维表格记录失败: {data}")

    items = data.get("data", {}).get("items", [])
    if len(items) > 1:
        raise RuntimeError(
            f"日期 {record_date} 已存在多条记录，请先在飞书中清理重复项"
        )
    return items[0].get("record_id") if items else None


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
        resp = requests.put(
            f"{url}/{record_id}", headers=headers, json=payload, timeout=10
        )
        action = "更新多维表格记录"
        operation = "updated"
    else:
        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        action = "新增多维表格记录"
        operation = "created"

    data = _response_json(resp, action)
    if data.get("code") != 0:
        raise RuntimeError(f"{action}失败: {data}")
    data["_operation"] = operation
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
