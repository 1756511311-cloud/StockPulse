"""StockPulse：股票資訊整合、價格門檻與比較儀表板。

執行：streamlit run app.py
"""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st

from analytics import build_summary_table, plot_comparison_chart, plot_single_stock
from data_fetcher import get_latest_quote, normalize_symbol, validate_symbol
from demo_data import demo_fundamentals, demo_history, demo_quote
from storage_alert import (
    add_alert, add_watchlist, check_alerts, get_alerts, get_watchlist,
    init_db, remove_alert, remove_watchlist,
)

st.set_page_config(page_title="StockPulse 股票監控與分析系統", page_icon="📈", layout="wide")
init_db()


@st.cache_data(ttl=600, show_spinner="正在取得歷史股價及基本面資料...")
def fetch_dashboard_data(symbols: tuple[str, ...], period: str):
    """歷史日線及基本面不是即時資料，10 分鐘快取降低 API 負擔。"""
    return build_summary_table(list(symbols), period=period)


@st.cache_data(ttl=240, show_spinner="正在取得最近可用報價...")
def fetch_latest_quotes(symbols: tuple[str, ...]):
    """四分鐘快取，配合開頁期間每五分鐘自動重跑。"""
    return {symbol: get_latest_quote(symbol) for symbol in symbols}


def display_number(value) -> str:
    try:
        numeric = float(value)
        if math.isfinite(numeric):
            return f"{numeric:.2f}"
    except (TypeError, ValueError):
        pass
    return "N/A"


# 側邊欄不在 fragment 裡，因為 Streamlit 不允許局部重跑時把新元件寫入 sidebar。
with st.sidebar:
    st.title("📈 StockPulse")
    st.caption("一頁式股票基本面、歷史走勢與價格提醒")
    demo_mode = st.toggle(
        "離線示範模式（合成資料）", value=False,
        help="開啟後不連接 Yahoo Finance；所有價格、EPS 與本益比均為虛構測試資料。",
    )
    if demo_mode:
        st.warning("示範模式：所有數據均非真實行情，僅供功能展示。")

    if st.button("🔄 立即重新取得資料", use_container_width=True):
        fetch_dashboard_data.clear()
        fetch_latest_quotes.clear()
        st.rerun()

    st.caption("開啟網頁期間，每約 5 分鐘重新檢查一次；不是逐筆即時報價，也不會背景推播。")
    st.divider()

    period_options = {
        "近 1 個月 (1M)": "1mo", "近 3 個月 (3M)": "3mo",
        "近 6 個月 (6M)": "6mo", "近 1 年 (1Y)": "1y", "今年以來 (YTD)": "ytd",
    }
    selected_label = st.selectbox("歷史走勢時間區間", list(period_options), index=1)
    selected_period = period_options[selected_label]
    st.divider()

    st.subheader("⭐ 自選股管理")
    new_sym_input = st.text_input(
        "輸入股票代號", placeholder="例：2330、0050、AAPL、6488.TWO",
        help="4–6 碼台股純數字預設加 .TW；上櫃股票請手動使用 .TWO。",
    )
    if st.button("➕ 加入自選股", use_container_width=True):
        normalized = normalize_symbol(new_sym_input)
        if not normalized:
            st.warning("請先輸入股票代號。")
        elif demo_mode or validate_symbol(normalized):
            if add_watchlist(normalized):
                st.success(f"已加入 {normalized}")
                fetch_dashboard_data.clear()
                fetch_latest_quotes.clear()
                st.rerun()
            else:
                st.info(f"{normalized} 已在清單中。")
        else:
            st.error(f"無法驗證 {normalized}，請確認代號及網路是否正常。")

    watchlist = get_watchlist()
    if watchlist:
        remove_symbol = st.selectbox("移除自選股", ["（請選擇）"] + watchlist)
        if st.button("🗑️ 確認移除", use_container_width=True):
            if remove_symbol == "（請選擇）":
                st.info("請先選擇欲移除的股票。")
            else:
                remove_watchlist(remove_symbol)
                fetch_dashboard_data.clear()
                fetch_latest_quotes.clear()
                st.rerun()

    st.divider()
    st.subheader("🔔 價格門檻提醒")
    if watchlist:
        alert_symbol = st.selectbox("監控標的", watchlist, key="alert_symbol")
        condition_label = st.radio(
            "觸發條件", ["高於或等於 (≥)", "低於或等於 (≤)"], horizontal=True,
        )
        condition = "above" if "高於" in condition_label else "below"
        target_price = st.number_input("目標價格", min_value=0.01, value=100.0, step=1.0)
        if st.button("💾 新增提醒條件", use_container_width=True):
            try:
                add_alert(alert_symbol, condition, target_price)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success(f"已設定 {alert_symbol} {condition_label} {target_price:.2f}")
                st.rerun()
    else:
        st.info("請先新增自選股後再設定提醒。")

    for alert in get_alerts():
        symbol = alert["symbol"]
        condition_text = "≥" if alert["condition"] == "above" else "≤"
        left, right = st.columns([4, 1])
        left.write(f"{symbol} {condition_text} {alert['target_price']:.2f}")
        if right.button("✕", key=f"remove_alert_{alert['id']}"):
            remove_alert(alert["id"])
            st.rerun()


st.header("📊 StockPulse — 股票監控與基本面整合儀表板")
st.caption(
    "整合自選股、歷史股價、EPS、歷史／預估本益比與價格條件。"
    "資訊僅供學習與研究，不構成買賣建議。"
)
if not watchlist:
    st.info("目前自選清單是空的，請從側邊欄新增股票代號。")
    st.stop()


@st.fragment(run_every="5m")
def dashboard(symbols: tuple[str, ...], period: str, use_demo: bool):
    """網頁保持開啟時每 5 分鐘局部更新；不保證 API 每次可即時回傳資料。"""
    if use_demo:
        summary, daily_prices, histories, fundamentals = build_summary_table(
            list(symbols), period=period,
            history_getter=demo_history,
            fundamentals_getter=demo_fundamentals,
        )
        quotes = {symbol: demo_quote(symbol) for symbol in symbols}
    else:
        summary, daily_prices, histories, fundamentals = fetch_dashboard_data(symbols, period)
        quotes = fetch_latest_quotes(symbols)

    st.subheader("📍 最新可取得報價與門檻判斷")
    quote_rows = []
    current_prices: dict[str, float] = {}
    for symbol in symbols:
        q = quotes.get(symbol)
        if q:
            current_prices[symbol] = q["price"]
        quote_rows.append({
            "股票代號": symbol,
            "最近可用價格": display_number(q.get("price")) if q else "N/A",
            "資料時間": q.get("as_of", "N/A") if q else "N/A",
            "資料種類": q.get("source", "無可用資料") if q else "無可用資料",
        })
    st.dataframe(pd.DataFrame(quote_rows), use_container_width=True, hide_index=True)
    st.caption(
        "報價來自 Yahoo Finance 近期 5 分鐘 K 線，無法取得時退回日線收盤價；"
        "可能延遲或停留在上一交易日。請以每列的資料時間與種類為準。"
        if not use_demo else "注意：本頁目前為合成測試資料，數值不代表真實股票。"
    )

    for alert in check_alerts(current_prices):
        symbol = alert["symbol"]
        word = "高於或等於" if alert["condition"] == "above" else "低於或等於"
        quote_info = quotes[symbol]
        st.warning(
            f"🔔 **門檻條件符合**：{symbol} 可取得價格 {alert['current_price']:.2f} "
            f"{word} {alert['target_price']:.2f}；"
            f"{quote_info['source']}，資料時間：{quote_info['as_of']}。"
        )

    st.subheader("📋 股票基本面與歷史資料摘要")
    st.dataframe(summary, use_container_width=True, hide_index=True)
    st.caption(
        "日線收盤價與最近可取得報價不同；區間價格報酬率未納入現金股利。"
        "EPS 為近 12 個月數值，本益比分別顯示歷史 P/E 與預估 Forward P/E；"
        "資料缺漏時顯示 N/A。"
    )

    st.subheader("📈 歷史走勢與比較")
    tab_compare, tab_single = st.tabs(["多檔價格報酬率比較", "個股 K 線與均線"])
    candidates = [symbol for symbol in symbols if symbol in histories]
    with tab_compare:
        selected = st.multiselect("選擇欲比較的股票", candidates, default=candidates)
        if selected:
            fig = plot_comparison_chart(histories, selected)
            if fig.data:
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("目前沒有可以計算比較報酬率的資料。")
        else:
            st.info("請至少選一檔股票。")

    with tab_single:
        if candidates:
            symbol = st.selectbox("選擇個股", candidates)
            hist = histories[symbol]
            fund = fundamentals.get(symbol, {})
            valid_close = pd.to_numeric(hist["Close"], errors="coerce").dropna()
            last_price = float(valid_close.iloc[-1])
            prev_price = float(valid_close.iloc[-2]) if len(valid_close) >= 2 else None
            diff = last_price - prev_price if prev_price is not None else None
            diff_pct = (diff / prev_price * 100) if prev_price and prev_price > 0 else None
            delta = f"{diff:+.2f} ({diff_pct:+.2f}%)" if diff_pct is not None else None

            a, b, c, d = st.columns(4)
            a.metric("最近日線收盤價", f"{last_price:.2f}", delta=delta)
            b.metric("EPS（近 12 個月）", display_number(fund.get("eps")))
            c.metric("歷史本益比", display_number(fund.get("pe_ratio")))
            d.metric("預估本益比", display_number(fund.get("forward_pe")))
            st.caption(f"{fund.get('name', symbol)} ｜ 幣別：{fund.get('currency') or '未提供'}")
            st.plotly_chart(plot_single_stock(symbol, hist), use_container_width=True)
        else:
            st.info("沒有可繪製的日線資料，請檢查股票代號或資料來源。")


dashboard(tuple(watchlist), selected_period, demo_mode)
