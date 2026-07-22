import unittest
from unittest.mock import Mock, patch

import feishu_push


def response(data):
    resp = Mock()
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
        self.assertTrue(mock_put.call_args.args[0].endswith("/records/rec123"))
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


if __name__ == "__main__":
    unittest.main()
