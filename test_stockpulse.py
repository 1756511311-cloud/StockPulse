"""StockPulse 單元測試：只用模擬資料，不連線 Yahoo Finance。"""

from __future__ import annotations

import math
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# 讓沒有安裝 yfinance 的離線 CI 也能測試資料處理邏輯；
# 若系統已安裝真實 yfinance，就直接使用真實套件並 mock 掉網路請求。
try:
    import yfinance
except ModuleNotFoundError:
    fake_yf = types.ModuleType("yfinance")
    fake_yf.Ticker = lambda symbol: None
    sys.modules["yfinance"] = fake_yf

import analytics as ana
import data_fetcher as df
import demo_data as demo
import storage_alert as sa


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db = tmp_path / "temp_stockpulse.db"
    monkeypatch.setattr(sa, "DB_PATH", db)
    sa.init_db()
    return db


@pytest.fixture
def sample_data():
    dates = pd.date_range("2026-11-02", periods=25, freq="B")
    close = np.arange(100, 125, dtype=float)
    return pd.DataFrame({
        "Open": close - 1, "High": close + 2,
        "Low": close - 2, "Close": close,
        "Volume": np.arange(25) * 100 + 10_000,
    }, index=dates)


@pytest.mark.parametrize("raw,normalized", [
    (" 2330 ", "2330.TW"), ("0050", "0050.TW"),
    ("006208", "006208.TW"), ("aapl", "AAPL"),
    ("6488.two", "6488.TWO"),
])
def test_normalize_symbol(raw, normalized):
    assert df.normalize_symbol(raw) == normalized


def test_clean_history_drops_bad_close_and_keeps_numeric():
    src = pd.DataFrame({"Close": [100, None, 0, "104"], "Volume": [100, 200, 300, 400]},
                       index=pd.date_range("2026-11-01", periods=4))
    clean = df._clean_history(src)
    assert len(clean) == 2
    assert clean["Close"].tolist() == [100.0, 104.0]


def test_validate_invalid_symbol_without_network(monkeypatch):
    monkeypatch.setattr(df, "get_stock_history", lambda *args, **kwargs: pytest.fail("shouldn't fetch"))
    assert not df.validate_symbol("@@@")


def test_validate_valid_symbol_with_mock_history(monkeypatch, sample_data):
    monkeypatch.setattr(df, "get_stock_history", lambda *args, **kwargs: sample_data)
    assert df.validate_symbol("2330")


def test_get_latest_quote_prefers_intraday(monkeypatch, sample_data):
    class FakeTicker:
        def history(self, **kw):
            if kw["interval"] == "5m":
                return sample_data.tail(2)
            pytest.fail("intraday success should not call daily fallback")
    monkeypatch.setattr(df.yf, "Ticker", lambda symbol: FakeTicker())
    quote = df.get_latest_quote("AAPL")
    assert quote["price"] == 124
    assert quote["intraday"] is True
    assert "5 分鐘" in quote["source"]


def test_get_latest_quote_falls_back_to_daily(monkeypatch, sample_data):
    class FakeTicker:
        def history(self, **kw):
            if kw["interval"] == "5m":
                return pd.DataFrame()
            return sample_data.tail(2)
    monkeypatch.setattr(df.yf, "Ticker", lambda symbol: FakeTicker())
    quote = df.get_latest_quote("AAPL")
    assert quote["price"] == 124
    assert quote["intraday"] is False
    assert "非即時" in quote["source"]


def test_get_latest_quote_handles_api_failure(monkeypatch):
    class FakeTicker:
        def history(self, **kw):
            raise RuntimeError("API error")
    monkeypatch.setattr(df.yf, "Ticker", lambda symbol: FakeTicker())
    assert df.get_latest_quote("AAPL") is None


def test_fundamentals_separates_trailing_forward(monkeypatch):
    class FakeTicker:
        info = {"shortName": "Example", "trailingEps": 5.2,
                "trailingPE": None, "forwardPE": 10.1, "currency": "TWD"}
    monkeypatch.setattr(df.yf, "Ticker", lambda symbol: FakeTicker())
    f = df.get_stock_fundamentals("2330")
    assert f["eps"] == 5.2
    assert f["pe_ratio"] is None
    assert f["forward_pe"] == 10.1


def test_db_initialization_does_not_reset_watchlist(temp_db):
    sa.remove_watchlist("0050.TW")
    sa.init_db()
    assert "0050.TW" not in sa.get_watchlist()


def test_watchlist_add_duplicate_remove(temp_db):
    assert sa.add_watchlist("AAPL") is True
    assert sa.add_watchlist("AAPL") is False
    assert sa.get_watchlist().count("AAPL") == 1
    sa.remove_watchlist("AAPL")
    assert "AAPL" not in sa.get_watchlist()


def test_price_alert_compare_and_delete(temp_db):
    sa.add_alert("2330.TW", "above", 100.0)
    sa.add_alert("2330.TW", "below", 200.0)
    assert len(sa.check_alerts({"2330.TW": 100.0})) == 2
    assert len(sa.check_alerts({"2330.TW": 300.0})) == 1
    assert len(sa.check_alerts({"2330.TW": 50.0})) == 1
    aid = sa.get_alerts()[0]["id"]
    sa.remove_alert(aid)
    assert len(sa.get_alerts()) == 1
    sa.remove_watchlist("2330.TW")
    assert len(sa.get_alerts()) == 0


@pytest.mark.parametrize("bad_price", [0, -1, float("nan"), float("inf"), "xyz"])
def test_alert_rejects_invalid_target(temp_db, bad_price):
    with pytest.raises(ValueError):
        sa.add_alert("2330.TW", "above", bad_price)


def test_alert_rejects_orphan_and_invalid_condition(temp_db):
    with pytest.raises(ValueError):
        sa.add_alert("BAD", "above", 10)
    with pytest.raises(ValueError):
        sa.add_alert("2330.TW", "equal", 10)


def test_alert_skips_nonfinite_current_prices(temp_db):
    sa.add_alert("2330.TW", "above", 100)
    for price in (float("nan"), float("inf"), -2, 0, None):
        assert sa.check_alerts({"2330.TW": price}) == []


def test_summary_missing_volume_is_na(sample_data):
    sample_data.loc[sample_data.index[-1], "Volume"] = np.nan
    f = lambda sym: {"name": sym, "eps": 1.0, "pe_ratio": None, "forward_pe": 10, "currency": "TWD"}
    summary, closes, h, fundamentals = ana.build_summary_table(
        ["2330.TW"], history_getter=lambda sym, period: sample_data,
        fundamentals_getter=f,
    )
    assert summary.iloc[0]["成交量"] == "N/A"
    assert summary.iloc[0]["歷史本益比 (P/E)"] == "N/A"
    assert closes["2330.TW"] == 124.0


def test_summary_zero_initial_price_yields_na(sample_data):
    sample_data.loc[sample_data.index[0], "Close"] = 0
    f = lambda sym: {"name": sym, "eps": None, "pe_ratio": None, "forward_pe": None}
    summary, *_ = ana.build_summary_table(
        ["AAPL"], history_getter=lambda sym, period: sample_data,
        fundamentals_getter=f,
    )
    assert summary.iloc[0]["區間報酬 (3mo) (%)"] == "N/A"
    assert summary.iloc[0]["日漲跌幅 (%)"] == "+0.81%"


def test_summary_only_one_bar_has_unknown_daily_return(sample_data):
    f = lambda sym: {"name": sym}
    summary, *_ = ana.build_summary_table(
        ["AAPL"], history_getter=lambda sym, period: sample_data.tail(1),
        fundamentals_getter=f,
    )
    assert summary.iloc[0]["日漲跌幅 (%)"] == "N/A"


def test_summary_empty_history_still_has_fundamentals():
    f = lambda sym: {"name": sym, "eps": 2.5, "pe_ratio": 18}
    summary, prices, histories, _ = ana.build_summary_table(
        ["AAPL"], history_getter=lambda sym, period: pd.DataFrame(),
        fundamentals_getter=f,
    )
    assert summary.iloc[0]["日線收盤價"] == "N/A"
    assert summary.iloc[0]["EPS（近 12 個月）"] == "2.50"
    assert prices == histories == {}


def test_charts_valid_and_invalid_base(sample_data):
    fig = ana.plot_single_stock("AAPL", sample_data)
    assert len(fig.data) == 3
    figcmp = ana.plot_comparison_chart({"AAPL": sample_data}, ["AAPL"])
    assert len(figcmp.data) == 1
    bad = sample_data.copy()
    bad.loc[bad.index[0], "Close"] = 0
    assert len(ana.plot_comparison_chart({"AAPL": bad}, ["AAPL"]).data) == 0


def test_demo_data_is_deterministic():
    a, b = demo.demo_history("2330.TW"), demo.demo_history("2330.TW")
    pd.testing.assert_frame_equal(a, b)
    assert demo.demo_quote("2330.TW")["price"] > 0
