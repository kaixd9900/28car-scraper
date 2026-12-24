"""Regression tests for 28car scraper HTTP validation and zero-row guard."""
from __future__ import annotations

from datetime import datetime
import unittest
from unittest.mock import MagicMock, patch

import scrape


def _make_response(status_code: int, body: str) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = body.encode("big5hkscs", errors="replace")
    resp.headers = {}
    return resp


def _make_client() -> scrape.Client:
    client = object.__new__(scrape.Client)
    client.s = MagicMock()
    client.delay = (0.0, 0.0)
    client.host = "https://dj1jdjkadk.28car.com"
    client._last = 0.0
    return client


class TestClientFetchValidation(unittest.TestCase):
    @patch("scrape.time.sleep")
    def test_rejects_http_403_with_large_body(self, mock_sleep):
        client = _make_client()
        body = "<html><head><title>Forbidden</title></head><body>" + ("x" * 5000) + "</body></html>"
        client.s.post.return_value = _make_response(403, body)

        with self.assertRaises(RuntimeError):
            client.fetch("sell_lst.php", {"h_f_ty": "1", "h_f_mk": "7"})

        # Fast-fail on persistent 401/403 instead of burning all 5 retries.
        self.assertLessEqual(client.s.post.call_count, 2)

    @patch("scrape.time.sleep")
    def test_rejects_cloudflare_interstitial_200(self, mock_sleep):
        client = _make_client()
        body = (
            "<html><head><title>Just a moment...</title></head>"
            "<body>" + ("x" * 4000) + "</body></html>"
        )
        client.s.post.return_value = _make_response(200, body)

        with self.assertRaises(RuntimeError):
            client.fetch("sell_lst.php", {"h_f_ty": "1", "h_f_mk": "7"})

    @patch("scrape.time.sleep")
    def test_accepts_valid_28car_page_with_cf_beacon(self, mock_sleep):
        client = _make_client()
        body = (
            "<html><head><title>易發車網 28car.com</title></head><body>"
            + ("<div>car</div>" * 400)
            + "<script>var u='/cdn-cgi/challenge-platform/scripts/jsd/main.js';</script>"
            "</body></html>"
        )
        client.s.post.return_value = _make_response(200, body)

        text = client.fetch("sell_lst.php", {"h_f_ty": "1", "h_f_mk": "7"})
        self.assertIn("易發車網", text)
        self.assertEqual(client.s.post.call_count, 1)


class TestZeroRowGuard(unittest.TestCase):
    @patch("scrape.Client")
    def test_scrape_raises_when_all_makes_return_zero_rows(self, mock_client_cls):
        client = MagicMock()
        client.fetch.return_value = "<html><head><title>Empty</title></head><body>no rows</body></html>"
        mock_client_cls.return_value = client

        cfg = scrape.load_config()
        now = datetime.now(scrape.HKT)
        with self.assertRaises(RuntimeError):
            scrape.scrape(cfg, now)


if __name__ == "__main__":
    unittest.main()
