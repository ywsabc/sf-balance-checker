import unittest
from unittest.mock import Mock, patch

import feishu_push


def response(data):
    resp = Mock()
    resp.status_code = 200
    resp.raise_for_status.return_value = None
    resp.json.return_value = data
    return resp


class BitableWriteTests(unittest.TestCase):
    @patch("feishu_push.requests.put")
    @patch("feishu_push.requests.get")
    @patch("feishu_push.requests.post")
    def test_updates_existing_record(self, mock_post, mock_get, mock_put):
        mock_post.return_value = response(
            {"code": 0, "tenant_access_token": "tenant-token"}
        )
        mock_get.return_value = response(
            {"code": 0, "data": {"items": [{"record_id": "rec123"}]}}
        )
        mock_put.return_value = response({"code": 0, "data": {}})

        result = feishu_push.write_to_bitable(
            "app-id",
            "app-secret",
            "app-token",
            "table-id",
            {"日期": 123},
            record_date="2026-07-22",
        )

        self.assertEqual(result["_operation"], "updated")
        self.assertTrue(
            mock_put.call_args.kwargs["url"].endswith("/records/rec123")
        )
        self.assertEqual(mock_post.call_count, 1)

    @patch("feishu_push.requests.get")
    @patch("feishu_push.requests.post")
    def test_creates_record_when_date_is_missing(self, mock_post, mock_get):
        mock_post.side_effect = [
            response({"code": 0, "tenant_access_token": "tenant-token"}),
            response({"code": 0, "data": {}}),
        ]
        mock_get.return_value = response({"code": 0, "data": {"items": []}})

        result = feishu_push.write_to_bitable(
            "app-id",
            "app-secret",
            "app-token",
            "table-id",
            {"日期": 123},
            record_date="2026-07-22",
        )

        self.assertEqual(result["_operation"], "created")
        self.assertEqual(mock_post.call_count, 2)

    @patch("feishu_push.time.sleep")
    @patch("feishu_push.requests.post")
    def test_retries_tenant_token_read_timeout(self, mock_post, mock_sleep):
        mock_post.side_effect = [
            feishu_push.requests.ReadTimeout("slow response"),
            response({"code": 0, "tenant_access_token": "tenant-token"}),
        ]

        token = feishu_push._get_tenant_access_token(
            "app-id", "app-secret"
        )

        self.assertEqual(token, "tenant-token")
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(
            mock_post.call_args.kwargs["timeout"],
            feishu_push.REQUEST_TIMEOUT,
        )
        mock_sleep.assert_called_once_with(2)

    @patch("feishu_push.time.sleep")
    @patch("feishu_push.requests.put")
    @patch("feishu_push.requests.get")
    @patch("feishu_push.requests.post")
    def test_retries_idempotent_record_update(
        self, mock_post, mock_get, mock_put, mock_sleep
    ):
        mock_post.return_value = response(
            {"code": 0, "tenant_access_token": "tenant-token"}
        )
        mock_get.return_value = response(
            {"code": 0, "data": {"items": [{"record_id": "rec123"}]}}
        )
        mock_put.side_effect = [
            feishu_push.requests.ReadTimeout("slow update"),
            response({"code": 0, "data": {}}),
        ]

        result = feishu_push.write_to_bitable(
            "app-id",
            "app-secret",
            "app-token",
            "table-id",
            {"日期": 123},
            record_date="2026-07-23",
        )

        self.assertEqual(result["_operation"], "updated")
        self.assertEqual(mock_put.call_count, 2)
        mock_sleep.assert_called_once_with(2)

    @patch("feishu_push.time.sleep")
    @patch("feishu_push.requests.post")
    def test_reports_error_after_three_token_retries(
        self, mock_post, mock_sleep
    ):
        mock_post.side_effect = feishu_push.requests.ReadTimeout(
            "slow response"
        )

        with self.assertRaisesRegex(RuntimeError, "已自动重试 3 次"):
            feishu_push._get_tenant_access_token(
                "app-id", "app-secret"
            )

        self.assertEqual(mock_post.call_count, 4)
        self.assertEqual(mock_sleep.call_count, 3)

    @patch("feishu_push.time.sleep")
    @patch("feishu_push.requests.put")
    @patch("feishu_push.requests.get")
    @patch("feishu_push.requests.post")
    def test_create_timeout_rechecks_date_before_updating(
        self, mock_post, mock_get, mock_put, mock_sleep
    ):
        mock_post.side_effect = [
            response({"code": 0, "tenant_access_token": "tenant-token"}),
            feishu_push.requests.ReadTimeout("write result unknown"),
        ]
        mock_get.side_effect = [
            response({"code": 0, "data": {"items": []}}),
            response(
                {
                    "code": 0,
                    "data": {"items": [{"record_id": "rec-after-timeout"}]},
                }
            ),
        ]
        mock_put.return_value = response({"code": 0, "data": {}})

        result = feishu_push.write_to_bitable(
            "app-id",
            "app-secret",
            "app-token",
            "table-id",
            {"日期": 123},
            record_date="2026-07-23",
        )

        self.assertEqual(result["_operation"], "updated")
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(mock_put.call_count, 1)
        self.assertTrue(
            mock_put.call_args.kwargs["url"].endswith(
                "/records/rec-after-timeout"
            )
        )
        mock_sleep.assert_called_once_with(2)


if __name__ == "__main__":
    unittest.main()
