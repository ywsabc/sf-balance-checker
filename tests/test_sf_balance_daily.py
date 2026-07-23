import contextlib
import io
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from sf_balance_daily import (
    _parse_cookie_jar,
    date_to_feishu_timestamp_ms,
    extract_subject_id,
    fetch_web_balance,
    get_cookie,
    get_yesterday_balance,
    main,
    parse_financial_info,
)


class BalanceParsingTests(unittest.TestCase):
    def test_extracts_subject_id_from_page_state(self):
        self.assertEqual(
            extract_subject_id('<script>{"subjectId":"subject-123"}</script>'),
            "subject-123",
        )

    def test_extracts_subject_id_from_escaped_page_state(self):
        self.assertEqual(
            extract_subject_id(r'<script>{\"subjectId\":\"subject_456\"}</script>'),
            "subject_456",
        )

    def test_extracts_subject_id_from_visible_support_link(self):
        self.assertEqual(
            extract_subject_id("https://example.test/?prefill_subject_id=subject789"),
            "subject789",
        )

    def test_rejects_page_without_subject_id(self):
        with self.assertRaises(ValueError):
            extract_subject_id("<html>login</html>")

    def test_parses_financial_info_used_by_balance_page(self):
        self.assertEqual(
            parse_financial_info(
                {
                    "data": {
                        "financialInfo": {
                            "balance": "1234567890000",
                            "remainingCreditLine": "0",
                        }
                    }
                }
            ),
            {
                "balance": 1.2345,
                "remainingCreditLine": 0.0,
            },
        )

    def test_zero_balance_is_valid(self):
        payload = {
            "data": {
                "financialInfo": {
                    "balance": "0",
                    "remainingCreditLine": "0",
                }
            }
        }
        self.assertEqual(parse_financial_info(payload)["balance"], 0.0)

    def test_missing_credit_line_matches_page_default(self):
        payload = {"data": {"financialInfo": {"balance": "1250000000000"}}}
        self.assertEqual(
            parse_financial_info(payload)["remainingCreditLine"],
            0.0,
        )

    def test_rejects_old_total_balance_fields(self):
        with self.assertRaises(ValueError):
            parse_financial_info(
                {
                    "data": {
                        "financialInfo": {
                            "totalBalance": "39.87",
                            "chargeBalance": "39.87",
                        }
                    }
                }
            )

    def test_rejects_negative_or_non_finite_values(self):
        for value in ("-1", "nan", "inf", "1.2345"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_financial_info(
                        {"data": {"financialInfo": {"balance": value}}}
                    )


class HistoryTests(unittest.TestCase):
    def test_yesterday_requires_calendar_yesterday(self):
        history = {
            "2026-07-20": {"totalBalance": 10.0},
            "2026-07-22": {"totalBalance": 8.0},
        }
        self.assertIsNone(get_yesterday_balance(history, "2026-07-22"))

    def test_yesterday_returns_exact_previous_day(self):
        history = {"2026-07-21": {"balance": 9.0}}
        self.assertEqual(get_yesterday_balance(history, "2026-07-22"), 9.0)

    def test_yesterday_accepts_legacy_history(self):
        history = {"2026-07-21": {"totalBalance": 9.0}}
        self.assertEqual(get_yesterday_balance(history, "2026-07-22"), 9.0)

    def test_feishu_date_uses_cst_midnight_milliseconds(self):
        self.assertEqual(date_to_feishu_timestamp_ms("1970-01-01"), -28_800_000)


class CookieTests(unittest.TestCase):
    def test_qinglong_metadata_auto_creates_daily_task(self):
        source = (
            Path(__file__).resolve().parents[1] / "sf_balance_daily.py"
        ).read_text(encoding="utf-8")
        self.assertIn("# cron: 0 8 * * *", source)
        self.assertIn("# name: 硅基流动余额日报", source)

    def test_parses_plain_cookie_header(self):
        jar = _parse_cookie_jar("session=abc; user=123")
        self.assertEqual(jar.get("session", domain=".siliconflow.cn"), "abc")
        self.assertEqual(jar.get("user", domain=".siliconflow.cn"), "123")

    def test_parses_netscape_cookie_and_filters_other_domains(self):
        raw = "\n".join(
            [
                "# Netscape HTTP Cookie File",
                ".siliconflow.cn\tTRUE\t/\tTRUE\t0\tsession\tabc",
                ".example.com\tTRUE\t/\tTRUE\t0\tforeign\tsecret",
            ]
        )
        jar = _parse_cookie_jar(raw)
        self.assertEqual(jar.get("session", domain=".siliconflow.cn"), "abc")
        self.assertIsNone(jar.get("foreign"))

    @patch.dict(os.environ, {"CF_COOKIE": "", "COOKIE_STR": "legacy=ok"})
    def test_get_cookie_accepts_legacy_variable(self):
        self.assertEqual(
            get_cookie().get("legacy", domain=".siliconflow.cn"), "ok"
        )

    @patch("sf_balance_daily.requests.Session")
    def test_fetch_web_balance_uses_page_financial_endpoint(
        self, mock_session_class
    ):
        page_resp = Mock()
        page_resp.raise_for_status.return_value = None
        page_resp.url = "https://cloud.siliconflow.cn/me/expensebill"
        page_resp.text = '<script>{"subjectId":"subject-123"}</script>'
        data_resp = Mock()
        data_resp.raise_for_status.return_value = None
        data_resp.json.return_value = {
            "data": {
                        "financialInfo": {
                            "balance": "1234567890000",
                            "remainingCreditLine": "0",
                }
            }
        }
        session = mock_session_class.return_value
        session.get.side_effect = [page_resp, data_resp]
        jar = _parse_cookie_jar("session=abc")

        self.assertEqual(
            fetch_web_balance(jar),
            {"balance": 1.2345, "remainingCreditLine": 0.0},
        )
        session.cookies.update.assert_called_once_with(jar)
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(
            session.get.call_args_list[1].args[0],
            "https://cloud.siliconflow.cn/"
            "walletd-server/api/v1/subject/profile/peek",
        )
        self.assertNotIn("Cookie", session.get.call_args_list[1].kwargs["headers"])
        self.assertEqual(
            session.get.call_args_list[1].kwargs["headers"]["X-Subject-Id"],
            "subject-123",
        )

    @patch("sf_balance_daily.requests.Session")
    def test_fetch_web_balance_rejects_login_redirect(self, mock_session_class):
        page_resp = Mock()
        page_resp.raise_for_status.return_value = None
        page_resp.url = "https://account.siliconflow.cn/login"
        mock_session_class.return_value.get.return_value = page_resp

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                fetch_web_balance(_parse_cookie_jar("session=expired"))

    @patch("sf_balance_daily.update_history")
    @patch("sf_balance_daily.load_config")
    @patch("sf_balance_daily.fetch_web_balance")
    @patch("sf_balance_daily.get_cookie")
    @patch("sys.argv", ["sf_balance_daily.py", "--check-web"])
    def test_check_web_skips_history_and_feishu_config(
        self,
        mock_get_cookie,
        mock_fetch_web_balance,
        mock_load_config,
        mock_update_history,
    ):
        mock_get_cookie.return_value = _parse_cookie_jar("session=abc")
        mock_fetch_web_balance.return_value = {
            "balance": 1.0,
            "remainingCreditLine": 0.0,
        }

        with contextlib.redirect_stdout(io.StringIO()):
            main()

        mock_load_config.assert_not_called()
        mock_update_history.assert_not_called()

    @patch("sf_balance_daily.update_history")
    @patch("sf_balance_daily.load_config")
    @patch("sf_balance_daily.fetch_web_balance")
    @patch("sf_balance_daily.get_cookie")
    @patch("sys.argv", ["sf_balance_daily.py"])
    def test_auto_task_without_feishu_uses_web_check_mode(
        self,
        mock_get_cookie,
        mock_fetch_web_balance,
        mock_load_config,
        mock_update_history,
    ):
        mock_load_config.return_value = {
            "app_id": "",
            "app_secret": "",
            "app_token": "",
            "table_id": "",
        }
        mock_get_cookie.return_value = _parse_cookie_jar("session=abc")
        mock_fetch_web_balance.return_value = {
            "balance": 1.0,
            "remainingCreditLine": 0.0,
        }

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main()

        self.assertIn("未配置飞书，自动仅检查网页余额", output.getvalue())
        mock_load_config.assert_called_once_with()
        mock_update_history.assert_not_called()

    @patch("sf_balance_daily.write_to_bitable")
    @patch("sf_balance_daily.update_history")
    @patch("sf_balance_daily.load_config")
    @patch("sf_balance_daily.fetch_web_balance")
    @patch("sf_balance_daily.get_cookie")
    @patch("sys.argv", ["sf_balance_daily.py"])
    def test_auto_task_with_feishu_writes_record(
        self,
        mock_get_cookie,
        mock_fetch_web_balance,
        mock_load_config,
        mock_update_history,
        mock_write_to_bitable,
    ):
        mock_load_config.return_value = {
            "app_id": "app-id",
            "app_secret": "app-secret",
            "app_token": "app-token",
            "table_id": "table-id",
        }
        mock_get_cookie.return_value = _parse_cookie_jar("session=abc")
        mock_fetch_web_balance.return_value = {
            "balance": 1.0,
            "remainingCreditLine": 0.0,
        }
        mock_update_history.return_value = (
            {"2026-07-23": {"balance": 1.0}},
            "2026-07-23",
        )
        mock_write_to_bitable.return_value = {"_operation": "created"}

        with contextlib.redirect_stdout(io.StringIO()):
            main()

        mock_update_history.assert_called_once()
        mock_write_to_bitable.assert_called_once()

    @patch("sf_balance_daily.fetch_web_balance")
    @patch("sf_balance_daily.get_cookie")
    @patch("sf_balance_daily.load_config")
    @patch("sys.argv", ["sf_balance_daily.py"])
    def test_auto_task_rejects_partial_feishu_config(
        self, mock_load_config, mock_get_cookie, mock_fetch_web_balance
    ):
        mock_load_config.return_value = {
            "app_id": "app-id",
            "app_secret": "",
            "app_token": "",
            "table_id": "",
        }
        mock_get_cookie.return_value = _parse_cookie_jar("session=abc")

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                main()

        mock_fetch_web_balance.assert_not_called()


if __name__ == "__main__":
    unittest.main()
