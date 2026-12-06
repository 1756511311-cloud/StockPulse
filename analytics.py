"""股票整理、計算與 Plotly 圖表。"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from data_fetcher import get_stock_fundamentals, get_stock_history


def _finite_positive(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and f > 0 else None


def _format_optional_float(value) -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return "N/A"
    return f"{f:.2f}" if math.isfinite(f) else "N/A"


def _pct_change(current, initial) -> float | None:
    """分母無效時回傳 None，不虛構為 0%。"""
    curr = _finite_positive(current)
    base = _finite_positive(initial)
    return (curr / base - 1.0) * 100 if curr is not None and base is not None else None


def _format_pct(value) -> str:
    if value is None or not math.isfinite(value):
        return "N/A"
    return f"{value:+.2f}%"


def build_summary_table(
    symbols: list[str], period: str = "3mo",
    history_getter=None, fundamentals_getter=None,
) -> tuple[pd.DataFrame, dict[str, float], dict[str, pd.DataFrame], dict[str, dict]]:
    """整理每檔股票日線收盤價、漲跌幅及基本面（與最新盤中報價分開）。"""
    history_getter = history_getter or get_stock_history
    fundamentals_getter = fundamentals_getter or get_stock_fundamentals
    rows: list[dict] = []
    daily_closes: dict[str, float] = {}
    history_map: dict[str, pd.DataFrame] = {}
    fundamentals_map: dict[str, dict] = {}

    for sym in symbols:
        hist = history_getter(sym, period=period)
        fund = fundamentals_getter(sym)
        fundamentals_map[sym] = fund
        row = {
            "股票代號": sym,
            "名稱": fund.get("name") or sym,
            "日線收盤價": "N/A",
            "日漲跌幅 (%)": "N/A",
            f"區間報酬 ({period}) (%)": "N/A",
            "成交量": "N/A",
            "EPS（近 12 個月）": _format_optional_float(fund.get("eps")),
            "歷史本益比 (P/E)": _format_optional_float(fund.get("pe_ratio")),
            "預估本益比 (Forward P/E)": _format_optional_float(fund.get("forward_pe")),
            "幣別": fund.get("currency") or "N/A",
        }
        if hist is not None and not hist.empty and "Close" in hist:
            closes = pd.to_numeric(hist["Close"], errors="coerce")
            valid_closes = closes.loc[np.isfinite(closes) & (closes > 0)]
            if not valid_closes.empty:
                history_map[sym] = hist
                latest_close = float(valid_closes.iloc[-1])
                daily_closes[sym] = latest_close
                row["日線收盤價"] = round(latest_close, 2)
                if len(valid_closes) >= 2:
                    row["日漲跌幅 (%)"] = _format_pct(
                        _pct_change(latest_close, valid_closes.iloc[-2])
                    )
                row[f"區間報酬 ({period}) (%)"] = _format_pct(
                    _pct_change(latest_close, closes.iloc[0])
                )
                if "Volume" in hist:
                    vol = pd.to_numeric(hist["Volume"], errors="coerce").iloc[-1]
                    if pd.notna(vol) and np.isfinite(vol) and vol >= 0:
                        row["成交量"] = f"{int(vol):,}"
        rows.append(row)

    return pd.DataFrame(rows), daily_closes, history_map, fundamentals_map


def plot_single_stock(symbol: str, hist_df: pd.DataFrame) -> go.Figure:
    """K 線與 5／20 日均線；僅用具備完整 OHLC 的列繪製 K 線。"""
    fig = go.Figure()
    if hist_df is None or hist_df.empty or "Close" not in hist_df:
        fig.update_layout(title=f"{symbol} 無可用歷史資料")
        return fig

    df = hist_df.copy()
    for column in ("Open", "High", "Low", "Close"):
        if column not in df:
            df[column] = np.nan
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df.sort_index()
    df["MA5"] = df["Close"].rolling(window=5, min_periods=5).mean()
    df["MA20"] = df["Close"].rolling(window=20, min_periods=20).mean()
    candles = df.dropna(subset=["Open", "High", "Low", "Close"])

    if not candles.empty:
        fig.add_trace(go.Candlestick(
            x=candles.index, open=candles["Open"], high=candles["High"],
            low=candles["Low"], close=candles["Close"], name="K 線",
            increasing_line_color="#ef5350", decreasing_line_color="#26a69a",
        ))
    for column, label, color in (
        ("MA5", "MA5（5 日線）", "#ffa726"),
        ("MA20", "MA20（20 日線）", "#42a5f5"),
    ):
        fig.add_trace(go.Scatter(
            x=df.index, y=df[column], mode="lines", name=label,
            line=dict(color=color, width=1.5),
        ))
    fig.update_layout(
        title=f"{symbol} 歷史日線價格與均線", xaxis_title="日期",
        yaxis_title="價格（原始貨幣）", xaxis_rangeslider_visible=False,
        height=460, margin=dict(l=20, r=20, t=50, b=20),
    )
    return fig


def plot_comparison_chart(
    history_map: dict[str, pd.DataFrame], selected_symbols: list[str]
) -> go.Figure:
    """以各股票區間第一日收盤價為基準，比較價格報酬率（未含股利）。"""
    fig = go.Figure()
    for sym in selected_symbols:
        df = history_map.get(sym)
        if df is None or df.empty or "Close" not in df:
            continue
        close = pd.to_numeric(df["Close"], errors="coerce")
        if close.empty:
            continue
        base_price = _finite_positive(close.iloc[0])
        if base_price is None:
            continue
        values = (close / base_price - 1.0) * 100
        values = values.where(np.isfinite(values))
        if values.dropna().empty:
            continue
        fig.add_trace(go.Scatter(
            x=df.index, y=values, mode="lines", name=sym,
            hovertemplate="%{y:+.2f}%<extra>%{fullData.name}</extra>",
        ))
    fig.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.6)
    fig.update_layout(
        title="多檔股票價格累積報酬率比較（未含股利）",
        xaxis_title="日期", yaxis_title="累積價格報酬率 (%)",
        height=460, margin=dict(l=20, r=20, t=50, b=20),
    )
    return fig
