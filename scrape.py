#!/usr/bin/env python3
"""28car.com 私人賣車庫爬蟲.

每個車廠翻「未售」列表 (按更新時間由新到舊)，直到超過 lookback_days，
用 config.yaml 入面嘅 regex 篩選車款，再入詳細頁攞電話 / 簡評 / 原價。

輸出:
  data/listings.json   所有見過嘅盤 (first_seen / 價錢歷史)，用嚟判斷新盤同減價
  data/latest.csv      今次符合條件嘅盤
  data/latest.md       同上，GitHub 上直接睇到嘅表格
  data/report.html     同上，可搜尋/排序嘅 HTML 報告
並且 (如有設定 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID) 推送新盤同減價。
"""
from __future__ import annotations

import csv
import html
import json
import logging
import os
import random
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml
from bs4 import BeautifulSoup

import notify
import report

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"
HKT = ZoneInfo("Asia/Hong_Kong")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
FALLBACK_HOST = "https://dj1jdjkadk.28car.com"
PUBLIC_URL = "https://www.28car.com/sell_dsp.php?h_vid={vid}&h_vw=y"

log = logging.getLogger("28car")


@dataclass
class Listing:
    sid: str                 # 28car 編號, e.g. s2828343
    vid: str                 # 內部 id (用嚟開詳細頁)
    make: str
    model: str
    fuel: str
    seats: str
    engine: str
    transmission: str
    year: int | None
    price: int | None
    price_dropped: bool
    updated: str             # ISO datetime (HKT)
    summary: str
    matched: str = ""        # config 入面嘅車款名
    group: str = ""          # core / similar
    contact: str = ""
    original_price: int | None = None
    mileage: str = ""
    photo: str = ""
    url: str = ""
    first_seen: str = ""
    is_new: bool = False
    prev_price: int | None = None
    extra: dict = field(default_factory=dict)


BLOCK_TITLES = ("just a moment", "attention required", "access denied", "cloudflare")


def _page_title(text: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", text or "", flags=re.I | re.S)
    if not m:
        return ""
    return re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:80]


# --------------------------------------------------------------------------- HTTP
class Client:
    def __init__(self, delay: tuple[float, float]):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.8"})
        self.delay = delay
        self.host = self._resolve_host()
        self._last = 0.0

    def _resolve_host(self) -> str:
        """www.28car.com 用 frameset 包住，真正內容喺 dj1xxxxx.28car.com 鏡像。"""
        try:
            r = self.s.get(
                "https://www.28car.com/index2.php?tourl=%2Fsell_lst.php",
                allow_redirects=False, timeout=30,
            )
            loc = r.headers.get("location", "")
            m = re.match(r"(https?://[^/]+)", loc)
            if m:
                log.info("content host: %s", m.group(1))
                return m.group(1)
            title = _page_title(r.content.decode("big5hkscs", errors="replace"))
            log.warning("resolve host unexpected response (status %s, loc=%r, title=%r), using fallback %s", r.status_code, loc, title, FALLBACK_HOST)
        except requests.RequestException as e:
            log.warning("resolve host failed: %s", e)
        return FALLBACK_HOST

    def _wait(self):
        gap = random.uniform(*self.delay)
        elapsed = time.time() - self._last
        if elapsed < gap:
            time.sleep(gap - elapsed)

    def fetch(self, path: str, data: dict | None = None) -> str:
        url = f"{self.host}/{path.lstrip('/')}"
        for attempt in range(1, 6):
            self._wait()
            try:
                if data is None:
                    r = self.s.get(url, timeout=40, headers={"Referer": f"{self.host}/sell_lst.php"})
                else:
                    r = self.s.post(url, data=data, timeout=40, headers={"Referer": f"{self.host}/sell_lst.php"})
                self._last = time.time()
                text = r.content.decode("big5hkscs", errors="replace")
            except requests.RequestException as e:
                self._last = time.time()
                log.warning("request error (%s), retry %d", e, attempt)
                time.sleep(10 * attempt)
                continue
            title = _page_title(text)
            title_low = title.lower()
            is_blocked = any(k in title_low for k in BLOCK_TITLES)
            if r.status_code != 200 or "msg_busy.php" in text or len(text) < 3000 or is_blocked:
                log.warning(
                    "28car invalid/blocked page (status %s, %d bytes, title=%r), attempt %d/5",
                    r.status_code, len(text), title, attempt,
                )
                if r.status_code in (401, 403) and attempt >= 2:
                    raise RuntimeError(f"HTTP {r.status_code} blocked fetching {url} (title={title!r})")
                wait = 20 * attempt
                time.sleep(wait)
                continue
            return text
        raise RuntimeError(f"failed to fetch {url} after retries")


# --------------------------------------------------------------------------- parsing
def _txt(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def _int(s: str) -> int | None:
    d = re.sub(r"[^\d]", "", s or "")
    return int(d) if d else None


def parse_update(ddmm: str, hhmm: str, now: datetime) -> datetime | None:
    try:
        d, m = map(int, ddmm.split("/"))
        hh, mm = map(int, hhmm.split(":"))
        dt = datetime(now.year, m, d, hh, mm, tzinfo=HKT)
    except ValueError:
        return None
    if dt > now + timedelta(days=1):  # 例如一月睇到 12/xx => 上年
        dt = dt.replace(year=now.year - 1)
    return dt


def parse_list(page: str, now: datetime) -> tuple[list[Listing], int]:
    soup = BeautifulSoup(page, "html.parser")
    total_pages = 1
    m = re.search(r"genPage\((\d+),\s*\d+\)", page)
    if m:
        total_pages = int(m.group(1))

    out: list[Listing] = []
    for cell in soup.select("td[id^=rw_]"):
        title = cell.get("title", "")
        sid_m = re.search(r"(s\d+)", title)
        click = cell.find("td", onclick=re.compile(r"goDsp"))
        vid_m = re.search(r"goDsp\(\d+,\s*(\d+)", click.get("onclick", "")) if click else None
        if not (sid_m and vid_m):
            continue
        rows = click.find_all("tr")
        cols = rows[0].find_all("td", recursive=False) if rows else []
        if len(cols) < 7:
            continue
        make = _txt(cols[0].find("b"))
        model_el = cols[0].find_all("font")
        model = _txt(model_el[-1]) if model_el else ""
        summary = _txt(rows[1]) if len(rows) > 1 else ""
        summary = re.sub(r"\(由於已售.*?\)", "", summary).strip()

        # 右邊更新時間 "14/12<br>15:43"
        upd_dt = None
        side = cell.find_all("td", onclick=re.compile(r"'y'\)"))
        if side:
            tm = re.search(r"(\d{1,2}/\d{1,2})\s*(\d{1,2}:\d{2})", side[0].get_text(" "))
            if tm:
                upd_dt = parse_update(tm.group(1), tm.group(2), now)

        out.append(Listing(
            sid=sid_m.group(1),
            vid=vid_m.group(1),
            make=make,
            model=model,
            fuel=_txt(cols[1]),
            seats=_txt(cols[2]),
            engine=_txt(cols[3]).replace(" ", ""),
            transmission=_txt(cols[4]),
            year=_int(_txt(cols[5])),
            price=_int(_txt(cols[6])),
            price_dropped="drop.gif" in str(cols[6]),
            updated=upd_dt.isoformat() if upd_dt else "",
            summary=summary,
            url=PUBLIC_URL.format(vid=vid_m.group(1)),
        ))
    return out, total_pages


def parse_detail(page: str) -> dict:
    soup = BeautifulSoup(page, "html.parser")
    for t in soup(["script", "style"]):
        t.decompose()
    lines = [l.strip() for l in soup.get_text("\n").split("\n") if l.strip()]
    # 頁頂搜尋 dropdown 都有「簡評」「聯絡」字眼，所以由記錄編號 (s1234567) 嗰行開始搵
    body = next((i for i, l in enumerate(lines) if re.fullmatch(r"s\d{5,}", l)), 0)

    def after(label: str, stop: tuple[str, ...] = ()) -> str:
        try:
            i = lines.index(label, body)
        except ValueError:
            return ""
        vals = []
        for l in lines[i + 1:]:
            if l in stop:
                break
            vals.append(l)
            if not stop:
                break
        return " ".join(vals)

    info = {
        "summary": after("簡評", ("售價",)),
        "contact": after("聯絡人資料"),
        "updated_exact": after("更新日期"),
    }
    price_block = after("售價", ("聯絡人資料",))
    m = re.search(r"原價\s*\$?\s*([\d,]+)", price_block)
    info["original_price"] = _int(m.group(1)) if m else None
    img = soup.find("img", src=re.compile(r"data/image/sell/.*_m\.jpg"))
    info["photo"] = img["src"] if img else ""
    return info


MILEAGE_RE = re.compile(
    r"(\d[\d,.xX]*\s*(?:(?:萬|千)[幾餘多]?\s*(?:公里|咪|KM|km|Km|kM|K\b|k\b)|(?:公里|KM|km|Km|kM))|\d{2,}[\d,.xX]*\s*(?:K\b|k\b|咪))"
)


def extract_mileage(text: str) -> str:
    m = MILEAGE_RE.search(text or "")
    return m.group(1).replace(" ", "") if m else ""


# --------------------------------------------------------------------------- main logic
def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    # 測試用: LOOKBACK_DAYS=1 python scrape.py
    if os.environ.get("LOOKBACK_DAYS"):
        cfg["lookback_days"] = float(os.environ["LOOKBACK_DAYS"])
    groups = set(cfg.get("include_groups") or ["core", "similar"])
    cfg["_models"] = [
        {**m, "_re": re.compile(m["pattern"], re.I)}
        for m in cfg["models"] if m.get("group", "core") in groups
    ]
    return cfg


def match_model(lst: Listing, make_key: str, models: list[dict]) -> dict | None:
    text = lst.model.upper()
    for m in models:
        if m["make"] != make_key:
            continue
        if not m["_re"].search(text):
            continue
        if m.get("min_year") and (lst.year or 0) < m["min_year"]:
            continue
        return m
    return None


def scrape(cfg: dict, now: datetime) -> list[Listing]:
    client = Client(tuple(cfg.get("request_delay_sec", [5, 9])))
    cutoff = now - timedelta(days=cfg.get("lookback_days", 7))
    max_price = cfg.get("max_price")
    used_makes = {m["make"] for m in cfg["_models"]}
    results: list[Listing] = []
    total_rows = 0

    for make_key, make_id in cfg["makes"].items():
        if make_key not in used_makes:
            continue
        form = {"h_f_ty": "1", "h_f_mk": str(make_id)}
        if cfg.get("only_unsold", True):
            form["h_f_do"] = "1"
        page_no, total = 1, 1
        seen_make = 0
        while page_no <= min(total, cfg.get("max_pages_per_make", 40)):
            page = client.fetch("sell_lst.php", {**form, "h_page": str(page_no)})
            rows, total = parse_list(page, now)
            if not rows:
                if page_no == 1:
                    log.warning("%s page 1 returned 0 rows (%d bytes, title=%r)", make_key, len(page), _page_title(page))
                break
            total_rows += len(rows)
            reached_cutoff = False
            for r in rows:
                seen_make += 1
                if not r.updated:
                    continue
                if datetime.fromisoformat(r.updated) < cutoff:
                    reached_cutoff = True
                    continue
                if max_price and r.price and r.price > max_price:
                    continue
                m = match_model(r, make_key, cfg["_models"])
                if m:
                    r.matched, r.group = m["name"], m.get("group", "core")
                    results.append(r)
            log.info("%s page %d/%d: %d rows, %d matches so far", make_key, page_no, total, len(rows), len(results))
            if reached_cutoff:
                break
            page_no += 1

    if total_rows == 0:
        raise RuntimeError("Scraped 0 listing rows across all makes — aborting without overwriting existing data")

    # 同一個盤可能出現喺兩頁 (翻頁期間有人更新)
    uniq: dict[str, Listing] = {}
    for r in results:
        uniq.setdefault(r.sid, r)
    results = list(uniq.values())

    if cfg.get("fetch_details", True):
        prev = load_state()
        total_n, fetched, cached = len(results), 0, 0
        for idx, r in enumerate(results, 1):
            old = prev.get(r.sid)
            if old and old.get("price") == r.price and old.get("contact"):
                # 舊盤、價錢冇變 (多數只係「推頂」)，用返上次嘅詳細資料，慳 request
                r.contact = old.get("contact") or ""
                r.original_price = old.get("original_price")
                r.photo = old.get("photo") or ""
                r.summary = old.get("summary") or r.summary
                cached += 1
            else:
                try:
                    d = parse_detail(client.fetch(f"sell_dsp.php?h_vid={r.vid}&h_vw=1"))
                    r.summary = d["summary"] or r.summary
                    r.contact = d["contact"]
                    r.original_price = d["original_price"]
                    r.photo = f"{client.host}/{d['photo']}" if d["photo"] else ""
                    fetched += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("detail %s failed: %s", r.sid, e)
            if idx % 20 == 0 or idx == total_n:
                log.info("details: %d/%d (fetched %d, cached %d)", idx, total_n, fetched, cached)
    for r in results:
        r.mileage = extract_mileage(r.summary)
    return results


def load_state() -> dict:
    p = DATA / "listings.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def update_state(results: list[Listing], now: datetime) -> tuple[list[Listing], list[Listing]]:
    state = load_state()
    first_run = not state
    new, drops = [], []
    today = now.isoformat(timespec="minutes")
    for r in results:
        old = state.get(r.sid)
        if old is None:
            r.first_seen = today
            r.is_new = True
            new.append(r)
            history = [[today, r.price]]
        else:
            r.first_seen = old.get("first_seen", today)
            history = old.get("price_history", [])
            if r.price and old.get("price") and r.price < old["price"]:
                r.prev_price = old["price"]
                drops.append(r)
            if r.price != old.get("price"):
                history.append([today, r.price])
        rec = asdict(r)
        rec.pop("extra", None)
        rec["price_history"] = history
        rec["last_seen"] = today
        state[r.sid] = rec

    # 清走 60 日冇再見過嘅舊記錄，避免檔案無限變大
    limit = (now - timedelta(days=60)).isoformat()
    state = {k: v for k, v in state.items() if v.get("last_seen", "") >= limit}
    DATA.mkdir(exist_ok=True)
    (DATA / "listings.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8"
    )
    if first_run:
        log.info("first run: %d listings recorded", len(new))
    return new, drops


CSV_FIELDS = [
    "group", "matched", "make", "model", "year", "price", "original_price", "mileage",
    "engine", "transmission", "updated", "first_seen", "is_new", "contact", "summary", "url", "sid",
]


def write_outputs(results: list[Listing], now: datetime):
    DATA.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    with open(DATA / "latest.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in results:
            w.writerow(asdict(r))
    (DATA / "latest.md").write_text(report.markdown(results, now), encoding="utf-8")
    html_text = report.html_report(results, now)
    (DATA / "report.html").write_text(html_text, encoding="utf-8")
    (DOCS / "index.html").write_text(html_text, encoding="utf-8")


def sort_key(r: Listing):
    return (0 if r.group == "core" else 1, r.matched, -(r.year or 0), r.price or 10**9)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    now = datetime.now(HKT)
    results = scrape(cfg, now)
    results.sort(key=sort_key)
    new, drops = update_state(results, now)
    write_outputs(results, now)
    log.info("done: %d matches, %d new, %d price drops", len(results), len(new), len(drops))
    notify.telegram(results, new, drops, now)
    return 0


if __name__ == "__main__":
    sys.exit(main())
