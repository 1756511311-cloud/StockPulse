# StockPulse（修正版）

StockPulse 是 Python / Streamlit 課堂專題：一頁式股票資料整理、自選股、EPS／本益比、歷史走勢、多檔比較與價格門檻提醒。

## 安裝與啟動

請安裝 Python 3.10 以上，在本資料夾開啟終端機：

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Streamlit 會顯示本機網址，通常為 `http://localhost:8501`。新增股票、自選股及價格提醒可從左側欄操作。

### 沒有網路時

左側開啟 **「離線示範模式（合成資料）」**：不呼叫 Yahoo Finance，能展示圖表、摘要與門檻判斷。所有示範數字均為虛構，絕非真實行情或財務資訊。若要測試新增真實股票代號，請關閉示範模式並連網。

## 功能與重要限制

- **基本面**：`trailingEps`、`trailingPE`、`forwardPE` 分開呈現。缺值顯示 N/A，不再拿 forward P/E 冒充 trailing P/E。
- **日線價格與價格報酬率**：使用 Yahoo Finance 未自動調整日線資料，計算價格變化；**未計入股利**，不代表總報酬。
- **最近可取得的報價**：價格提醒優先使用 5 分鐘 K 線最後一筆，失敗時退回日線；這些資料**可能延遲、並非逐筆即時報價**。介面會顯示來源種類與資料時間。
- **自動更新**：保持瀏覽器連線與 Streamlit 工作階段開啟時，介面約每 5 分鐘重新執行。日線／基本面快取 10 分鐘，近期報價快取 4 分鐘。**關閉網頁後不會背景監控，也不會推播手機**。
- **SQLite 資料庫**：首次執行在程式資料夾建立 `stockpulse.db`，預載 3 檔示範自選股。這是**單機／課堂展示**架構；沒有個人帳號隔離，請勿作為公開多使用者服務。
- **台股股票代號**：輸入 `2330` 會轉換成 `2330.TW`；上櫃市場請用明確的 `.TWO`（例如 `6488.TWO`）。
- **沒有接入交易帳戶、沒有自動下單、沒有投資建議**。資料存取可能遇到 API 限制、延遲或偶發失敗。

## 修正項目

1. 補齊原本空白的 `requirements.txt`。
2. 修正成交量缺值及無效數值可能導致的程式中斷。
3. 修正報酬率分母為零、缺少前一筆資料時的不正確計算。
4. 價格監控改為近期報價查詢，分開顯示日線與報價；不再把日線收盤價說成即時報價。
5. 加入 Streamlit `st.fragment(run_every="5m")` 的開頁期間自動更新；仍有 Yahoo API 延遲限制。
6. trailing P/E 與 forward P/E 分開顯示，避免混用。
7. 資料庫位置固定於程式資料夾；價格提醒與自選股輸入加強驗證。
8. 增加可以離線展示的合成資料模式、單元測試及錯誤處理。

## 測試

```bash
python -m pip install pytest
python -m pytest -q
```

測試使用模擬資料、SQLite 暫存資料庫，不必連線市場 API。請另外進行一次真實 API 和瀏覽器操作測試，以補充 HW5 的實作證據。

## 檔案

- `app.py`: Streamlit 儀表板和介面、自動刷新
- `data_fetcher.py`: yfinance 歷史股價、近期報價、基本面
- `analytics.py`: 摘要、價格報酬率、K 線與比較圖
- `storage_alert.py`: SQLite 自選股和門檻提醒
- `demo_data.py`: **非真實股價**的離線示範數據
- `tests/test_stockpulse.py`: 自動化邏輯測試
- `requirements.txt`: 相依套件

原始 ZIP 中的 `stockpulse.db` 含既有自選股資料，為避免將使用者資料附在重新分享的程式包裡，修正版 ZIP **不附帶舊資料庫**。如需保留舊清單，請自行將原資料庫複製到新程式資料夾，覆蓋首次建立的 `stockpulse.db` 前先備份。
