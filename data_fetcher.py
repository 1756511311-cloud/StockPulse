"""Yahoo Finance 資料存取：股價、近期報價、基本面。"""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)
TAIPEI_TZ = ZoneInfo("Asia/Taipei")
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9^][A-Z0-9.^=\-]{0,24}$")


def normalize_symbol(symbol: str) -> str:
    """台股 4–6 碼純數字預設為上市股票（.TW）；上櫃請手動使用 .TWO。"""
    clean = str(symbol).strip().upper()
    if clean.isdigit() and 4 <= len(clean) <= 6:
        return f"{clean}.TW"
    return clean


def _valid_symbol_shape(symbol: str) -> bool:
    return bool(SYMBOL_PATTERN.fullmatch(symbol))


def _numeric_or_none(value) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _clean_history(raw: pd.DataFrame, remove_tz: bool = True) -> pd.DataFrame:
    """丟棄缺少或無效收盤價的列，保留可供圖表使用的 OHLCV 欄位。"""
    if raw is None or raw.empty or "Close" not in raw.columns:
        return pd.DataFrame()

    df = raw.copy()
    for column in ("Open", "High", "Low", "Close", "Volume"):
        if column not in df.columns:
            df[column] = float("nan")
        df[column] = pd.to_numeric(df[column], errors="coerce")

    df = df.loc[df["Close"].notna() & (df["Close"] > 0) & (df["Close"] < float("inf"))]
    df = df.sort_index()
    if remove_tz and isinstance(df.index, pd.DatetimeIndex) and df.index.tz is not None:
        # 日線圖只顯示日期，不轉換成 UTC 日期，避免跨日錯位。
        df.index = df.index.tz_localize(None)
    return df


def validate_symbol(symbol: str) -> bool:
    """確認代號格式及 Yahoo Finance 是否回傳可用的日線資料。"""
    symbol = normalize_symbol(symbol)
    if not _valid_symbol_shape(symbol):
        return False
    return not get_stock_history(symbol, period="5d").empty


def get_stock_history(symbol: str, period: str = "3mo") -> pd.DataFrame:
    """取得日線原始價格資料（非即時）；不使用前向填補虛構價格。"""
    symbol = normalize_symbol(symbol)
    if not _valid_symbol_shape(symbol):
        return pd.DataFrame()
    try:
        raw = yf.Ticker(symbol).history(
            period=period, interval="1d", auto_adjust=False, actions=False, timeout=10
        )
        return _clean_history(raw)
    except Exception as exc:
        logger.warning("取得 %s 日線失敗: %s", symbol, exc)
        return pd.DataFrame()


def get_latest_quote(symbol: str) -> dict | None:
    """取近期可取得報價：優先 5m K 線，失敗時退回日線；絕不宣稱即時報價。

    回傳 price / as_of（台灣時間）/ source / intraday；若完全沒有資料則 None。
    注意：Yahoo Finance 報價可能延遲，5 分鐘 K 線不等於即時成交價。
    """
    symbol = normalize_symbol(symbol)
    if not _valid_symbol_shape(symbol):
        return None
    try:
        ticker = yf.Ticker(symbol)
    except Exception as exc:
        logger.warning("初始化 %s 報價查詢失敗: %s", symbol, exc)
        return None

    sources = (
        ("5d", "5m", "5 分鐘 K 線（可能延遲）", True),
        ("5d", "1d", "日線收盤價（非即時）", False),
    )
    for period, interval, source, intraday in sources:
        try:
            raw = ticker.history(
                period=period, interval=interval,
                auto_adjust=False, actions=False, timeout=10,
            )
            df = _clean_history(raw, remove_tz=False)
            if df.empty:
                continue
            price = _numeric_or_none(df["Close"].iloc[-1])
            if price is None or price <= 0:
                continue
            stamp = df.index[-1]
            if isinstance(stamp, (pd.Timestamp, datetime)):
                if not intraday:
                    # 日線索引通常是交易日午夜；不要呈現成 00:00 的實際成交時間。
                    stamp_text = stamp.strftime("%Y-%m-%d（交易日）")
                elif stamp.tzinfo is not None:
                    stamp_text = stamp.astimezone(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M（台灣時間）")
                else:
                    stamp_text = stamp.strftime("%Y-%m-%d %H:%M（來源時區未標示）")
            else:
                stamp_text = str(stamp)
            return {
                "symbol": symbol,
                "price": price,
                "as_of": stamp_text,
                "source": source,
                "intraday": intraday,
            }
        except Exception as exc:
            logger.warning("取得 %s 的 %s 報價失敗: %s", symbol, interval, exc)
    return None


def get_stock_fundamentals(symbol: str) -> dict:
    """EPS 為 trailingEps；本益比分別列出 trailingPE 和 forwardPE，不混用。"""
    symbol = normalize_symbol(symbol)
    result = {
        "symbol": symbol,
        "name": symbol,
        "eps": None,
        "pe_ratio": None,
        "forward_pe": None,
        "currency": "",
    }
    if not _valid_symbol_shape(symbol):
        return result
    try:
        info = yf.Ticker(symbol).info or {}
        result["name"] = info.get("shortName") or info.get("longName") or symbol
        result["eps"] = _numeric_or_none(info.get("trailingEps"))
        result["pe_ratio"] = _numeric_or_none(info.get("trailingPE"))
        result["forward_pe"] = _numeric_or_none(info.get("forwardPE"))
        result["currency"] = info.get("currency") or ""
    except Exception as exc:
        logger.warning("取得 %s 基本面失敗: %s", symbol, exc)
    return result
