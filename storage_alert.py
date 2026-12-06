"""本機 SQLite 自選股／門檻管理；僅供課堂單機展示。"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "stockpulse.db"
DEFAULT_WATCHLIST = ("2330.TW", "2317.TW", "0050.TW")


def _get_conn() -> sqlite3.Connection:
    return sqlite3.connect(str(DB_PATH), timeout=10)


def init_db() -> None:
    """首次啟動建立資料庫與示範自選股，不會重設使用者清單。"""
    is_new_db = not Path(DB_PATH).exists()
    with _get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS watchlist (
                symbol TEXT PRIMARY KEY,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                condition TEXT NOT NULL CHECK(condition IN ('above', 'below')),
                target_price REAL NOT NULL CHECK(target_price > 0),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        if is_new_db:
            conn.executemany(
                "INSERT OR IGNORE INTO watchlist (symbol) VALUES (?)",
                [(s,) for s in DEFAULT_WATCHLIST],
            )


def get_watchlist() -> list[str]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT symbol FROM watchlist ORDER BY added_at ASC, symbol ASC"
        ).fetchall()
    return [r[0] for r in rows]


def add_watchlist(symbol: str) -> bool:
    symbol = str(symbol).strip().upper()
    if not symbol:
        raise ValueError("股票代號不得為空")
    with _get_conn() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO watchlist (symbol) VALUES (?)", (symbol,))
        return cur.rowcount > 0


def remove_watchlist(symbol: str) -> None:
    with _get_conn() as conn:
        conn.execute("DELETE FROM alerts WHERE symbol = ?", (symbol,))
        conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))


def get_alerts() -> list[dict]:
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT id, symbol, condition, target_price FROM alerts ORDER BY id ASC"
        ).fetchall()
    return [
        {"id": r[0], "symbol": r[1], "condition": r[2], "target_price": r[3]}
        for r in rows
    ]


def add_alert(symbol: str, condition: str, target_price: float) -> None:
    if condition not in ("above", "below"):
        raise ValueError("condition 只能是 above 或 below")
    try:
        price = float(target_price)
    except (ValueError, TypeError):
        raise ValueError("目標價格須為有效數字") from None
    if not math.isfinite(price) or price <= 0:
        raise ValueError("目標價格必須大於 0 且為有限數字")
    with _get_conn() as conn:
        if conn.execute("SELECT 1 FROM watchlist WHERE symbol = ?", (symbol,)).fetchone() is None:
            raise ValueError("請先將股票加入自選股再設定提醒")
        conn.execute(
            "INSERT INTO alerts (symbol, condition, target_price) VALUES (?, ?, ?)",
            (symbol, condition, price),
        )


def remove_alert(alert_id: int) -> None:
    with _get_conn() as conn:
        conn.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))


def check_alerts(current_prices: dict[str, float]) -> list[dict]:
    """跳過缺值、非有限數字及異常價格，避免錯誤觸發。"""
    triggered = []
    for alert in get_alerts():
        value = current_prices.get(alert["symbol"])
        try:
            price = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(price) or price <= 0:
            continue
        target = alert["target_price"]
        if ((alert["condition"] == "above" and price >= target)
                or (alert["condition"] == "below" and price <= target)):
            triggered.append({**alert, "current_price": price})
    return triggered
