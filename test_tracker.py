#!/usr/bin/env python3
"""
Smoke test for tracker.py using mocked tweet + stock data.
Run: python test_tracker.py
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, ".")
from tracker import Mention, analyse, extract_tickers, get_stock_price


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

class TestExtractTickers(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(extract_tickers("Buying $AAPL and $TSLA today"), ["AAPL", "TSLA"])

    def test_deduplication(self):
        self.assertEqual(extract_tickers("$GME $GME moon $GME"), ["GME"])

    def test_no_tickers(self):
        self.assertEqual(extract_tickers("just a regular tweet"), [])

    def test_lowercase_accepted(self):
        # $aapl is normalised to $AAPL — people tweet both cases
        self.assertEqual(extract_tickers("love $aapl stock"), ["AAPL"])

    def test_mixed(self):
        # $aapl is also normalised, so both tickers are captured
        self.assertEqual(extract_tickers("$MSFT up 5% — ignoring $aapl"), ["MSFT", "AAPL"])

    def test_six_letter_ignored(self):
        # Tickers are max 5 chars
        self.assertEqual(extract_tickers("$TOOLONG is not a ticker"), [])


class TestMentionProfitCalc(unittest.TestCase):
    BASE = datetime(2024, 1, 15, tzinfo=timezone.utc)

    def _mention(self, buy, sell):
        return Mention(
            tweet_id=1,
            date=self.BASE,
            text="test",
            ticker="AAPL",
            buy_price=buy,
            sell_price=sell,
            sell_date=self.BASE + timedelta(days=30),
        )

    def test_profit(self):
        m = self._mention(100.0, 150.0)
        self.assertAlmostEqual(m.profit_pct, 50.0)

    def test_loss(self):
        m = self._mention(100.0, 80.0)
        self.assertAlmostEqual(m.profit_pct, -20.0)

    def test_break_even(self):
        m = self._mention(100.0, 100.0)
        self.assertAlmostEqual(m.profit_pct, 0.0)

    def test_no_prices(self):
        m = self._mention(None, None)
        self.assertIsNone(m.profit_pct)

    def test_pending(self):
        m = self._mention(100.0, None)
        self.assertIsNone(m.profit_pct)

    def test_result_label_profit(self):
        m = self._mention(100.0, 150.0)
        assert "+50.00%" in m.result_label

    def test_result_label_loss(self):
        m = self._mention(100.0, 50.0)
        assert "-50.00%" in m.result_label

    def test_result_label_pending(self):
        m = self._mention(100.0, None)
        assert "N/A" in m.result_label


class TestAnalyse(unittest.TestCase):
    """Test the analyse() function with fake tweet objects."""

    def _make_tweet(self, tweet_id, content, days_ago):
        t = MagicMock()
        t.id = tweet_id
        t.rawContent = content
        t.date = datetime.now(timezone.utc) - timedelta(days=days_ago)
        return t

    def test_analyse_basic(self):
        tweets = [
            self._make_tweet(1, "Loving $AAPL right now!", 60),
            self._make_tweet(2, "No tickers here", 50),
            self._make_tweet(3, "$TSLA to the moon and $NVDA", 40),
        ]

        with patch("tracker.get_stock_price", side_effect=lambda t, d: 100.0 if "buy" not in str(d) else 120.0):
            # Both buy and sell dates are in the past (60 and 40 days ago + 30 day window = fine)
            results = analyse(tweets, days=30, max_tweets=10)

        tickers = [m.ticker for m in results]
        # Tweet 2 has no tickers so only tweets 1 and 3 produce mentions
        self.assertIn("AAPL", tickers)
        self.assertIn("TSLA", tickers)
        self.assertIn("NVDA", tickers)
        self.assertNotIn(None, tickers)

    def test_analyse_pending_future(self):
        """Tweets from 5 days ago with a 30-day window should produce pending sells."""
        tweets = [self._make_tweet(1, "$GME yolo", 5)]

        with patch("tracker.get_stock_price", return_value=42.0):
            results = analyse(tweets, days=30, max_tweets=10)

        self.assertEqual(len(results), 1)
        self.assertIsNone(results[0].sell_price)  # sell date in future

    def test_analyse_max_tweets_respected(self):
        tweets = [self._make_tweet(i, f"${chr(65+i)*3} stock", 60) for i in range(10)]

        with patch("tracker.get_stock_price", return_value=50.0):
            results = analyse(tweets, days=30, max_tweets=3)

        self.assertEqual(len(results), 3)


class TestGetStockPriceMocked(unittest.TestCase):
    """Test get_stock_price with mocked HTTP responses."""

    def _mock_response(self, closes):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {
            "chart": {
                "result": [{
                    "indicators": {
                        "quote": [{"close": closes}]
                    }
                }]
            }
        }
        return resp

    def test_returns_first_close(self):
        with patch("tracker.requests.get", return_value=self._mock_response([185.5, 186.0])):
            price = get_stock_price("AAPL", datetime(2024, 1, 15, tzinfo=timezone.utc))
        self.assertAlmostEqual(price, 185.5)

    def test_skips_none_closes(self):
        with patch("tracker.requests.get", return_value=self._mock_response([None, None, 190.0])):
            price = get_stock_price("AAPL", datetime(2024, 1, 15, tzinfo=timezone.utc))
        self.assertAlmostEqual(price, 190.0)

    def test_empty_closes_returns_none(self):
        with patch("tracker.requests.get", return_value=self._mock_response([])):
            price = get_stock_price("AAPL", datetime(2024, 1, 15, tzinfo=timezone.utc))
        self.assertIsNone(price)

    def test_network_error_returns_none(self):
        with patch("tracker.requests.get", side_effect=Exception("network error")):
            price = get_stock_price("AAPL", datetime(2024, 1, 15, tzinfo=timezone.utc))
        self.assertIsNone(price)


if __name__ == "__main__":
    unittest.main(verbosity=2)
