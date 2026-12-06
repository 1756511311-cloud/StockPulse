"""離線展示專用：可重現的合成股票資料，絕不可作為真實投資資料。"""

from __future__ import annotations

import hashlib
import numpy as np
import pandas as pd


PERIOD_DAYS = {"1mo": 22, "3mo": 66, "6mo": 132, "1y": 260, "ytd": 220}


def _seed(symbol: str) -> int:
    return int.from_bytes(hashlib.sha256(symbol.encode("utf-8")).digest()[:4], "big")


def demo_history(symbol: str, period: str = "3mo") -> pd.DataFrame:
    rng = np.random.default_rng(_seed(symbol))
    dates = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=270)
    daily_growth = rng.normal(loc=0.0003, scale=0.017, size=len(dates))
    close = 80.0 * np.exp(np.cumsum(daily_growth))
    opens = close * (1.0 + rng.normal(0, 0.005, len(dates)))
    highs = np.maximum(opens, close) * (1.0 + rng.uniform(0, 0.01, len(dates)))
    lows = np.minimum(opens, close) * (1.0 - rng.uniform(0, 0.01, len(dates)))
    volumes = rng.integers(100_000, 2_000_000, len(dates))
    df = pd.DataFrame({
        "Open": opens, "High": highs, "Low": lows,
        "Close": close, "Volume": volumes,
    }, index=dates)
    return df.tail(PERIOD_DAYS.get(period, 66)).copy()


def demo_fundamentals(symbol: str) -> dict:
    eps = float(2 + _seed(symbol) % 100 / 10)
    return {
        "symbol": symbol, "name": f"{symbol}（示範）", "eps": eps,
        "pe_ratio": 13.2, "forward_pe": 12.5,
        "currency": "DEMO",
    }


def demo_quote(symbol: str) -> dict:
    hist = demo_history(symbol)
    return {
        "symbol": symbol,
        "price": float(hist["Close"].iloc[-1]),
        "as_of": "合成資料（非真實市場時間）",
        "source": "模擬價格（不代表真實行情）",
        "intraday": False,
    }
