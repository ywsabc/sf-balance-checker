#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""登录硅基流动并将网页 Cookie 同步到青龙环境变量。"""

import argparse
import getpass
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse

import requests


SILICONFLOW_URL = "https://cloud.siliconflow.cn/"
CST = timezone(timedelta(hours=8))


class SyncError(RuntimeError):
    """可安全展示给用户的同步错误。"""


def normalize_ql_url(value):
    """校验青龙地址并保留可能存在的反向代理路径。"""
    value = (value or "").strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SyncError("青龙地址必须是完整的 http:// 或 https:// URL")
    if parsed.username or parsed.password:
        raise SyncError("请勿把青龙用户名或密码写入 URL")
    if parsed.query or parsed.fragment:
        raise SyncError("青龙地址不能包含查询参数或片段")
    return value


def cookies_to_netscape(cookies):
    """将 Playwright Cookie 转为余额脚本支持的 Netscape 格式。"""
    lines = ["# Netscape HTTP Cookie File"]
    for cookie in cookies:
        domain = cookie.get("domain", "")
        normalized_domain = domain.lstrip(".").lower()
        if not (
            normalized_domain == "siliconflow.cn"
            or normalized_domain.endswith(".siliconflow.cn")
        ):
            continue

        name = cookie.get("name", "")
        value = cookie.get("value", "")
        if not name:
            continue
        if any(char in name + value for char in ("\t", "\r", "\n")):
            raise SyncError("Cookie 中包含不支持的控制字符")

        flag = "TRUE" if domain.startswith(".") else "FALSE"
        path = cookie.get("path") or "/"
        secure = "TRUE" if cookie.get("secure") else "FALSE"
        expires_value = cookie.get("expires") or 0
        expires = str(max(0, int(expires_value)))
        if cookie.get("httpOnly"):
            domain = "#HttpOnly_" + domain
        lines.append(
            "\t".join([domain, flag, path, secure, expires, name, value])
        )

    if len(lines) == 1:
        raise SyncError("登录完成后未找到 siliconflow.cn Cookie")
    return "\n".join(lines) + "\n"


def _find_edge_executable():
    candidates = []
    for root_name in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        root = os.environ.get(root_name)
        if root:
            candidates.append(
                os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe")
            )
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    raise SyncError("未找到 Microsoft Edge")


def _launch_external_edge(playwright):
    """启动普通 Edge，再通过仅监听本机的调试端口连接。"""
    profile = tempfile.TemporaryDirectory(prefix="sf-ql-edge-")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    process = subprocess.Popen(
        [
            _find_edge_executable(),
            "--new-window",
            "--no-first-run",
            "--no-default-browser-check",
            "--remote-debugging-address=127.0.0.1",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile.name}",
            SILICONFLOW_URL,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    endpoint = f"http://127.0.0.1:{port}"
    probe = requests.Session()
    probe.trust_env = False
    deadline = time.monotonic() + 15
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise SyncError("Edge 启动后意外退出")
            try:
                response = probe.get(f"{endpoint}/json/version", timeout=1)
                if response.ok:
                    browser = playwright.chromium.connect_over_cdp(endpoint)
                    if not browser.contexts:
                        raise SyncError("无法连接 Edge 登录窗口")
                    return browser.contexts[0], "Edge", profile, browser, process
            except requests.RequestException:
                pass
            time.sleep(0.2)
        raise SyncError("等待 Edge 登录窗口启动超时")
    except Exception:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        profile.cleanup()
        raise


def _launch_browser_context(playwright, preferred="auto"):
    choices = {
        "chrome": [("Chrome", "chrome")],
        "edge": [("Edge", "msedge")],
        "chromium": [("Chromium", None)],
        "auto": [("Chrome", "chrome"), ("Edge", "msedge"), ("Chromium", None)],
    }
    errors = []
    for label, channel in choices[preferred]:
        if label == "Edge":
            try:
                return _launch_external_edge(playwright)
            except Exception as e:
                errors.append(f"{label}: {type(e).__name__}")
                continue
        profile = tempfile.TemporaryDirectory(prefix="sf-ql-browser-")
        try:
            kwargs = {
                "headless": False,
                "ignore_default_args": ["--enable-automation"],
                "locale": "zh-CN",
                "no_viewport": True,
            }
            if channel:
                kwargs["channel"] = channel
            context = playwright.chromium.launch_persistent_context(
                profile.name,
                **kwargs,
            )
            return context, label, profile, None, None
        except Exception as e:
            profile.cleanup()
            errors.append(f"{label}: {type(e).__name__}")
    raise SyncError(
        "无法启动浏览器。请安装 Chrome/Edge，或执行 "
        "`python -m playwright install chromium`。尝试结果: " + ", ".join(errors)
    )


def capture_cookie_text(browser_name="auto", login_timeout=300):
    """打开浏览器等待用户登录，返回内存中的 Netscape Cookie 文本。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SyncError(
            "缺少 Playwright，请先执行 `python -m pip install -r requirements-sync.txt`"
        ) from e

    with sync_playwright() as playwright:
        context, label, profile, browser, process = _launch_browser_context(
            playwright, browser_name
        )
        print(f"已打开 {label}，请在浏览器中完成硅基流动登录。")
        page = context.pages[0] if context.pages else context.new_page()
        try:
            try:
                page.goto(
                    SILICONFLOW_URL,
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
            except Exception as e:
                raise SyncError("无法打开硅基流动登录页，请检查网络") from e
            deadline = time.monotonic() + login_timeout
            stable_since = None
            while time.monotonic() < deadline:
                dashboard_page = None
                for candidate in context.pages:
                    parsed = urlparse(candidate.url)
                    if (
                        (parsed.hostname or "").lower() == "cloud.siliconflow.cn"
                        and "login" not in parsed.path.lower()
                    ):
                        dashboard_page = candidate
                        break

                if dashboard_page:
                    if stable_since is None:
                        stable_since = time.monotonic()
                    elif time.monotonic() - stable_since >= 3:
                        dashboard_page.wait_for_timeout(2000)
                        return cookies_to_netscape(context.cookies())
                else:
                    stable_since = None
                time.sleep(1)
            raise SyncError("等待登录超时，请重新运行后在规定时间内完成登录")
        finally:
            try:
                if browser is not None:
                    browser.close()
                else:
                    context.close()
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                try:
                    profile.cleanup()
                except OSError:
                    pass


class QingLongClient:
    """仅使用 envs 权限的青龙 OpenAPI 客户端。"""

    def __init__(
        self,
        base_url,
        client_id,
        client_secret,
        verify_tls=True,
        timeout=15,
        session=None,
    ):
        self.base_url = normalize_ql_url(base_url)
        self.client_id = client_id
        self.client_secret = client_secret
        self.verify_tls = verify_tls
        self.timeout = timeout
        self.session = session or requests.Session()
        self.token = None

    def _request_data(self, method, path, params=None, json_body=None, auth=True):
        headers = {"Accept": "application/json"}
        if auth:
            if not self.token:
                raise SyncError("尚未获取青龙 OpenAPI Token")
            headers["Authorization"] = f"Bearer {self.token}"

        try:
            response = self.session.request(
                method,
                self.base_url + path,
                params=params,
                json=json_body,
                headers=headers,
                timeout=self.timeout,
                verify=self.verify_tls,
            )
            response.raise_for_status()
        except requests.RequestException as e:
            raise SyncError(f"青龙请求失败: {type(e).__name__}") from e

        try:
            payload = response.json()
        except ValueError as e:
            raise SyncError("青龙返回了非 JSON 响应，请检查地址和反向代理配置") from e
        if payload.get("code") != 200:
            message = payload.get("message") or "未知错误"
            raise SyncError(f"青龙 API 拒绝请求: {message}")
        return payload.get("data")

    def authenticate(self):
        data = self._request_data(
            "GET",
            "/open/auth/token",
            params={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            auth=False,
        )
        token = data.get("token") if isinstance(data, dict) else None
        if not token:
            raise SyncError("青龙未返回有效 Token")
        self.token = token

    def list_envs(self, name):
        data = self._request_data(
            "GET", "/open/envs", params={"searchValue": name}
        )
        return [item for item in (data or []) if item.get("name") == name]

    def sync_env(self, name, value):
        records = self.list_envs(name)
        if len(records) > 1:
            raise SyncError(
                f"青龙中存在多个同名变量 {name}，请先人工保留一个再同步"
            )

        if records:
            record = records[0]
            env_id = record.get("id", record.get("_id"))
            if env_id is None:
                raise SyncError("青龙环境变量缺少 ID，无法安全更新")
            body = {
                "id": env_id,
                "name": name,
                "value": value,
                "remarks": record.get("remarks") or "SiliconFlow Cookie 自动同步",
            }
            if record.get("labels") is not None:
                body["labels"] = record.get("labels")
            self._request_data("PUT", "/open/envs", json_body=body)
            if str(record.get("status")) == "1":
                self._request_data(
                    "PUT", "/open/envs/enable", json_body=[env_id]
                )
            action = "updated"
        else:
            self._request_data(
                "POST",
                "/open/envs",
                json_body=[
                    {
                        "name": name,
                        "value": value,
                        "remarks": "SiliconFlow Cookie 自动同步",
                    }
                ],
            )
            action = "created"

        verified = self.list_envs(name)
        if len(verified) != 1 or verified[0].get("value") != value:
            raise SyncError("青龙环境变量写入后的回读校验失败")
        return action


def _setting(cli_value, env_name, prompt, secret=False, default=""):
    value = cli_value or os.environ.get(env_name, "") or default
    if value:
        return value.strip()
    if not sys.stdin.isatty():
        raise SyncError(f"缺少配置 {env_name}")
    reader = getpass.getpass if secret else input
    return reader(prompt).strip()


def build_parser():
    parser = argparse.ArgumentParser(
        description="登录硅基流动并将 Cookie 自动同步到青龙"
    )
    parser.add_argument(
        "--ql-url",
        help="青龙面板地址，也可用 QL_URL",
    )
    parser.add_argument("--client-id", help="青龙 OpenAPI Client ID，也可用 QL_CLIENT_ID")
    parser.add_argument(
        "--env-name", default="CF_COOKIE", help="写入的青龙环境变量名"
    )
    parser.add_argument(
        "--browser",
        choices=("auto", "chrome", "edge", "chromium"),
        default="auto",
        help="用于登录的浏览器",
    )
    parser.add_argument("--login-timeout", type=int, default=300)
    parser.add_argument(
        "--insecure", action="store_true", help="允许青龙 HTTPS 使用不受信任证书"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="仅登录并获取凭据，不写入青龙"
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        ql_url = client_id = client_secret = None
        if not args.dry_run:
            ql_url = _setting(
                args.ql_url,
                "QL_URL",
                "青龙地址: ",
            )
            if urlparse(ql_url).scheme.lower() == "http":
                print(
                    "WARNING: 当前青龙地址使用 HTTP，Client Secret 将以明文传输；"
                    "请仅在可信内网使用。",
                    file=sys.stderr,
                )
            client_id = _setting(
                args.client_id, "QL_CLIENT_ID", "青龙 OpenAPI Client ID: "
            )
            client_secret = _setting(
                None,
                "QL_CLIENT_SECRET",
                "青龙 OpenAPI Client Secret（输入不回显）: ",
                secret=True,
            )

        cookie_text = capture_cookie_text(args.browser, args.login_timeout)
        print("已获取硅基流动登录凭据。")

        if args.dry_run:
            print("Dry-run 完成：未同步青龙，也未在磁盘保存登录凭据。")
            return 0

        client = QingLongClient(
            ql_url,
            client_id,
            client_secret,
            verify_tls=not args.insecure,
        )
        client.authenticate()
        action = client.sync_env(args.env_name, cookie_text)
        action_text = "更新" if action == "updated" else "创建"
        now = datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")
        print(f"青龙环境变量 {args.env_name} 已{action_text}并回读验证成功。")
        print(f"完成时间: {now}（UTC+8）")
        return 0
    except (SyncError, KeyboardInterrupt) as e:
        message = "用户取消" if isinstance(e, KeyboardInterrupt) else str(e)
        print(f"ERROR: {message}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"ERROR: 未预期错误 ({type(e).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
