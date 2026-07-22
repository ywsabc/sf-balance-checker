import contextlib
import io
import os
import unittest
from unittest.mock import Mock, patch

from sf_balance_daily import (
    _parse_cookie_jar,
    date_to_feishu_timestamp_ms,
    fetch_page,
    get_cookie,
    get_yesterday_balance,
    main,
    parse_balance,
)


class BalanceParsingTests(unittest.TestCase):
    def test_parses_subject_info(self):
        html = (
            '<script>subjectInfo = {"totalBalance":"8.88",'
            '"chargeBalance":"8.00","balance":"0.88"};</script>'
        )
        self.assertEqual(
            parse_balance(html),
            {
                "totalBalance": 8.88,
                "chargeBalance": 8.0,
                "giftBalance": 0.88,
            },
        )

    def test_zero_balance_is_valid(self):
        html = (
            '<script>subjectInfo = {"totalBalance":"0.00",'
            '"chargeBalance":"0.00","balance":"0.00"};</script>'
        )
        self.assertEqual(parse_balance(html)["totalBalance"], 0.0)

    def test_fallback_accepts_zero_balance(self):
        self.assertEqual(
            parse_balance('<div data-value="x">"totalBalance":"0.00"</div>')[
                "totalBalance"
            ],
            0.0,
        )

    def test_parse_failure_does_not_print_html(self):
        secret_html = "<html>secret-account-token</html>"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit):
                parse_balance(secret_html)
        self.assertNotIn("secret-account-token", output.getvalue())


class HistoryTests(unittest.TestCase):
    def test_yesterday_requires_calendar_yesterday(self):
        history = {
            "2026-07-20": {"totalBalance": 10.0},
            "2026-07-22": {"totalBalance": 8.0},
        }
        self.assertIsNone(get_yesterday_balance(history, "2026-07-22"))

    def test_yesterday_returns_exact_previous_day(self):
        history = {"2026-07-21": {"totalBalance": 9.0}}
        self.assertEqual(get_yesterday_balance(history, "2026-07-22"), 9.0)

    def test_feishu_date_uses_cst_midnight_milliseconds(self):
        self.assertEqual(date_to_feishu_timestamp_ms("1970-01-01"), -28_800_000)


class CookieTests(unittest.TestCase):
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

    @patch("sf_balance_daily.requests.get")
    def test_fetch_page_uses_cookie_jar(self, mock_get):
        resp = Mock()
        resp.raise_for_status.return_value = None
        resp.url = "https://cloud.siliconflow.cn/"
        resp.text = "<html>ok</html>"
        mock_get.return_value = resp
        jar = _parse_cookie_jar("session=abc")

        self.assertEqual(fetch_page(jar), "<html>ok</html>")
        kwargs = mock_get.call_args.kwargs
        self.assertIs(kwargs["cookies"], jar)
        self.assertNotIn("Cookie", kwargs["headers"])

    @patch("sf_balance_daily.requests.get")
    def test_fetch_page_rejects_login_redirect(self, mock_get):
        resp = Mock()
        resp.raise_for_status.return_value = None
        resp.url = "https://account.siliconflow.cn/login"
        resp.text = "<html>login</html>"
        mock_get.return_value = resp

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                fetch_page(_parse_cookie_jar("session=expired"))

    @patch("sf_balance_daily.update_history")
    @patch("sf_balance_daily.load_config")
    @patch("sf_balance_daily.parse_balance")
    @patch("sf_balance_daily.fetch_page")
    @patch("sf_balance_daily.get_cookie")
    @patch("sys.argv", ["sf_balance_daily.py", "--check-web"])
    def test_check_web_skips_history_and_feishu_config(
        self,
        mock_get_cookie,
        mock_fetch_page,
        mock_parse_balance,
        mock_load_config,
        mock_update_history,
    ):
        mock_get_cookie.return_value = _parse_cookie_jar("session=abc")
        mock_fetch_page.return_value = "<html></html>"
        mock_parse_balance.return_value = {
            "totalBalance": 1.0,
            "chargeBalance": 1.0,
            "giftBalance": 0.0,
        }

        with contextlib.redirect_stdout(io.StringIO()):
            main()

        mock_load_config.assert_not_called()
        mock_update_history.assert_not_called()


if __name__ == "__main__":
    unittest.main()
