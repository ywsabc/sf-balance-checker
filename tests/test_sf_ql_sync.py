import unittest
from unittest.mock import Mock, patch

from sf_ql_sync import (
    QingLongClient,
    SyncError,
    cookies_to_netscape,
    normalize_ql_url,
)
from sf_balance_daily import _parse_cookie_jar


class CookieExportTests(unittest.TestCase):
    def test_exports_only_siliconflow_cookies(self):
        text = cookies_to_netscape(
            [
                {
                    "domain": ".siliconflow.cn",
                    "path": "/",
                    "secure": True,
                    "expires": 0,
                    "name": "session",
                    "value": "abc",
                    "httpOnly": True,
                },
                {
                    "domain": ".example.com",
                    "path": "/",
                    "name": "foreign",
                    "value": "secret",
                },
            ]
        )
        self.assertIn("#HttpOnly_.siliconflow.cn", text)
        self.assertIn("session\tabc", text)
        self.assertNotIn("example.com", text)
        self.assertNotIn("foreign", text)
        jar = _parse_cookie_jar(text)
        self.assertEqual(jar.get("session", domain=".siliconflow.cn"), "abc")

    def test_rejects_empty_cookie_set(self):
        with self.assertRaises(SyncError):
            cookies_to_netscape([])


class QingLongClientTests(unittest.TestCase):
    def test_normalizes_reverse_proxy_url(self):
        self.assertEqual(
            normalize_ql_url("https://example.com/qinglong/"),
            "https://example.com/qinglong",
        )

    def test_rejects_credentials_in_url(self):
        with self.assertRaises(SyncError):
            normalize_ql_url("https://admin:password@example.com")

    def test_authenticate_does_not_log_or_store_secret_in_token(self):
        client = QingLongClient(
            "https://ql.example.com", "client-id", "client-secret"
        )
        with patch.object(
            client,
            "_request_data",
            return_value={"token": "access-token"},
        ) as request:
            client.authenticate()
        self.assertEqual(client.token, "access-token")
        self.assertEqual(request.call_args.kwargs["auth"], False)

    def test_creates_and_verifies_missing_env(self):
        client = QingLongClient("https://ql.example.com", "id", "secret")
        client.token = "token"
        with patch.object(
            client,
            "list_envs",
            side_effect=[[], [{"name": "CF_COOKIE", "value": "cookie"}]],
        ), patch.object(client, "_request_data") as request:
            action = client.sync_env("CF_COOKIE", "cookie")
        self.assertEqual(action, "created")
        self.assertEqual(request.call_args.args[:2], ("POST", "/open/envs"))

    def test_updates_enables_and_verifies_existing_env(self):
        client = QingLongClient("https://ql.example.com", "id", "secret")
        client.token = "token"
        existing = {
            "id": 7,
            "name": "CF_COOKIE",
            "value": "old",
            "status": "1",
            "remarks": "existing remark",
            "labels": ["siliconflow"],
        }
        with patch.object(
            client,
            "list_envs",
            side_effect=[[existing], [{"name": "CF_COOKIE", "value": "new"}]],
        ), patch.object(client, "_request_data") as request:
            action = client.sync_env("CF_COOKIE", "new")
        self.assertEqual(action, "updated")
        self.assertEqual(request.call_count, 2)
        update_body = request.call_args_list[0].kwargs["json_body"]
        self.assertEqual(update_body["remarks"], "existing remark")
        self.assertEqual(update_body["labels"], ["siliconflow"])
        self.assertEqual(
            request.call_args_list[1].args[:2], ("PUT", "/open/envs/enable")
        )

    def test_refuses_ambiguous_duplicate_envs(self):
        client = QingLongClient("https://ql.example.com", "id", "secret")
        client.token = "token"
        with patch.object(
            client,
            "list_envs",
            return_value=[{"id": 1}, {"id": 2}],
        ):
            with self.assertRaises(SyncError):
                client.sync_env("CF_COOKIE", "cookie")


if __name__ == "__main__":
    unittest.main()
