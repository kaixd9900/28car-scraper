# 28car 私人賣車庫 每日爬蟲

每日香港時間 **09:00** 用 GitHub Actions 爬 [28car 私人賣車庫](https://www.28car.com/sell_lst.php)，
搵出**最近 7 日內更新過、未售**嘅目標車款，推送去 Telegram，並將結果存入 `data/`。

📋 **互動網頁版（手機免登入、可搜尋／篩選／排序）：[https://kaixd9900.github.io/28car-scraper/](https://kaixd9900.github.io/28car-scraper/)**
📄 原始檔案：[Markdown](data/latest.md) · [CSV](data/latest.csv) · [HTML](docs/index.html)

## 目標車款

| 主要 (core) | 相近 (similar) |
|---|---|
| BMW 320i (G20, 2019+), 330i, 340i / M340i, 420i, 430i, 440i / M440i | BMW 330e, 325i/328i/335i, 428i/435i, 230i/M235i/M240i, M135i/M140i, M2/M3/M4 |
| Benz C43, C200, C300, CLA250, CLA45, A45 | Benz C180/C250/C260, C350e/C63, CLA200/220/35, A35/A250, Audi S3/RS3, A4/S4/A5/S5, VW Golf GTI/R |

想加減車款、設最高售價、或者只要主要車款 → 改 [`config.yaml`](config.yaml) 就得
（`include_groups: [core]` 就會唔要相近車款）。

## Telegram 設定（一次過）

1. Telegram 搵 **@BotFather** → `/newbot` → 攞到 bot token。
2. 同你個 bot 講句嘢（例如 `hi`），然後開
   `https://api.telegram.org/bot<TOKEN>/getUpdates`，搵 `"chat":{"id": ...}` 嗰個數字就係 chat id。
3. GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**：
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. **Actions → daily-28car-scrape → Run workflow** 手動試一次。

冇設定 secret 都照跑，只係唔推送，結果照樣寫入 `data/`。

## Telegram 推送內容

- 🆕 **新盤**：第一次見到嘅編號（第一次跑會將現有全部當新盤）
- ⬇️ **減價**：同上次記錄比較，售價低咗
- 單次推送最多詳細列出 **30 個**（優先顯示主要目標），並附上 [互動網頁版](https://kaixd9900.github.io/28car-scraper/) 連結，Telegram 撳開即用搜尋、車款篩選同價錢／年份排序（Telegram Bot Token 及 Chat ID 繼續加密存於 GitHub Secrets）。

## 運作方式

1. 解析 `www.28car.com` 轉去嘅內容 host（28car 用 frameset 包住鏡像網址）。
2. 每個車廠 (BMW / Benz / Audi / VW) POST `sell_lst.php`（私家車、未售），按更新時間由新到舊翻頁，去到 7 日前就停。
3. 用 regex 篩選型號（例如 `C200` 唔會撞 `GLC200`，`A45` 唔會撞 `CLA45`）。
4. 只為**新盤或者價錢有變嘅盤**入詳細頁攞電話、完整簡評、原價（慳 request）。
5. 每個 request 之間隨機等 5–9 秒；遇到 28car「busy」頁會自動退避重試。

## 本地執行

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scrape.py
```

> 注意：「一星期內」係按 28car 嘅**更新日期**計（28car 只顯示更新日期，冇刊登日期）。
> 真正新刊登嘅盤用 🆕 標示（以爬蟲第一次見到為準）。
