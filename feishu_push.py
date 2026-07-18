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

import requests


def _get_tenant_access_token(app_id, app_secret):
    """获取飞书 tenant_access_token"""
    resp = requests.post(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": app_id, "app_secret": app_secret},
        timeout=10,
    )
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(
            f"获取 tenant_access_token 失败: {data.get('msg', '未知错误')}"
        )
    return data["tenant_access_token"]


def write_to_bitable(app_id, app_secret, app_token, table_id, fields):
    """向飞书多维表格添加一条记录"""
    if not all([app_id, app_secret, app_token, table_id]):
        raise ValueError("飞书配置不完整，请检查环境变量")

    token = _get_tenant_access_token(app_id, app_secret)
    url = (
        f"https://open.feishu.cn/open-apis/bitable/v1/apps/"
        f"{app_token}/tables/{table_id}/records"
    )
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"fields": fields}

    resp = requests.post(url, headers=headers, json=payload, timeout=10)
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"多维表格写入失败: {data}")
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
