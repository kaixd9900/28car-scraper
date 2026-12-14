"""Telegram 推送: 新盤 + 減價。冇設定 secret 就自動略過。"""
from __future__ import annotations

from datetime import datetime
import html
import io
import json
import logging
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import requests

import report

log = logging.getLogger("28car.notify")
HKT = ZoneInfo("Asia/Hong_Kong")
MAX_LEN = 3900  # Telegram 上限 4096
MAX_ITEMS = 30  # 單次推送最多列出幾多架詳情，避免洗版


def _money(v) -> str:
    return f"${v:,}" if v else "-"


def _line(r, prefix: str = "") -> str:
    parts = [f"{prefix}<b>{html.escape(r.make)} {html.escape(r.model)}</b>"]
    meta = " · ".join(x for x in [str(r.year or ""), _money(r.price), r.mileage] if x)
    parts.append(meta)
    if r.prev_price:
        parts.append(f"⬇️ 由 {_money(r.prev_price)} 減到 {_money(r.price)}")
    if r.summary:
        s = r.summary if len(r.summary) <= 90 else r.summary[:90] + "…"
        parts.append(html.escape(s))
    if r.contact:
        parts.append(f"📞 {html.escape(r.contact)}")
    parts.append(f'<a href="{html.escape(r.url, quote=True)}">{html.escape(r.sid)}</a> · 更新 {r.updated[5:16].replace("T", " ")}')
    return "\n".join(parts)


def _chunks(header: str, blocks: list[str]):
    msg = header
    for b in blocks:
        if len(msg) + len(b) + 2 > MAX_LEN:
            yield msg
            msg = ""
        msg += ("\n\n" if msg else "") + b
    if msg:
        yield msg


def _send(token: str, chat_id: str, text: str, strict: bool = False):
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"},
        timeout=30,
    )
    if not r.ok:
        msg = f"Telegram API error {r.status_code}: {r.text[:300]}"
        if strict:
            raise RuntimeError(msg)
        log.warning("telegram error %s: %s", r.status_code, r.text[:300])


def _send_document(
    token: str,
    chat_id: str,
    content: Path | bytes,
    filename: str,
    caption: str = "",
    strict: bool = False,
):
    data_bytes = content.read_bytes() if isinstance(content, Path) else content
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendDocument",
        data={"chat_id": chat_id, "caption": caption[:1024]},
        files={"document": (filename, io.BytesIO(data_bytes), "text/html; charset=utf-8")},
        timeout=60,
    )
    if not r.ok:
        msg = f"Telegram sendDocument error {r.status_code}: {r.text[:300]}"
        if strict:
            raise RuntimeError(msg)
        log.warning("telegram sendDocument error %s: %s", r.status_code, r.text[:300])


def _record_ns(r: dict) -> SimpleNamespace:
    return SimpleNamespace(
        sid=r.get("sid") or "",
        vid=r.get("vid") or "",
        make=r.get("make") or "",
        model=r.get("model") or "",
        fuel=r.get("fuel") or "",
        seats=r.get("seats") or "",
        engine=r.get("engine") or "",
        transmission=r.get("transmission") or "",
        year=r.get("year"),
        price=r.get("price"),
        price_dropped=bool(r.get("price_dropped")),
        updated=r.get("updated") or "",
        summary=r.get("summary") or "",
        matched=r.get("matched") or "",
        group=r.get("group") or "core",
        contact=r.get("contact") or "",
        original_price=r.get("original_price"),
        mileage=r.get("mileage") or "",
        photo=r.get("photo") or "",
        url=r.get("url") or "",
        first_seen=r.get("first_seen") or "",
        is_new=bool(r.get("is_new")),
        prev_price=r.get("prev_price"),
    )


def _page_url(base: str, now: datetime) -> str:
    base = (base or "").strip()
    if not base:
        return ""
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}v={now:%Y%m%d%H%M}"


def telegram(results, new, drops, now):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        log.info("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set, skip notify")
        return

    date = now.strftime("%Y-%m-%d")
    core_n = sum(1 for r in results if r.group == "core")
    page_url = _page_url(os.environ.get("REPORT_URL") or "", now)
    report_path = Path(__file__).resolve().parent / "data" / "report.html"
    attach_html = (not page_url) and report_path.exists()

    header = (
        f"🚗 <b>28car 私人賣車 {date}</b>\n"
        f"一星期內符合: {len(results)} 個 (主要 {core_n} / 相近 {len(results) - core_n})\n"
        f"🆕 新盤 {len(new)} · ⬇️ 減價 {len(drops)}"
    )
    if page_url:
        header += f'\n🌐 <a href="{html.escape(page_url, quote=True)}">打開完整互動網頁（搜尋／篩選／排序）</a>'
    elif attach_html:
        header += "\n📋 完整車盤見下方 HTML 附件"

    new_sids = {r.sid for r in new}
    items: list[tuple[object, str]] = [
        (r, "🆕 " + ("" if r.group == "core" else "(相近) "))
        for r in sorted(new, key=lambda x: (x.group != "core", x.matched, -(x.year or 0)))
    ]
    items.extend(
        (r, "⬇️ " + ("" if r.group == "core" else "(相近) "))
        for r in sorted(drops, key=lambda x: (x.group != "core", x.matched, -(x.year or 0)))
        if r.sid not in new_sids
    )

    blocks = [_line(r, prefix) for r, prefix in items[:MAX_ITEMS]]
    if len(items) > MAX_ITEMS:
        if page_url:
            more = (
                f"… 另外仲有 {len(items) - MAX_ITEMS} 個新盤/減價，請打開網頁睇完整列表：\n"
                f'🌐 <a href="{html.escape(page_url, quote=True)}">打開完整互動網頁</a>'
            )
        else:
            more = f"… 另外仲有 {len(items) - MAX_ITEMS} 個新盤/減價，請打開下方 HTML 附件睇完整列表。"
        blocks.append(more)
    if not blocks:
        blocks.append("今日冇新盤 / 減價。")

    chunks = list(_chunks(header, blocks))
    for i, text in enumerate(chunks):
        if i > 0:
            time.sleep(1.2)
        _send(token, chat_id, text)

    if attach_html:
        time.sleep(1.2)
        _send_document(
            token,
            chat_id,
            report_path,
            f"28car_{date}.html",
            caption=f"📋 28car 一星期內完整列表 {date}（{len(results)} 個：主要 {core_n} / 相近 {len(results) - core_n}）",
        )
    log.info("telegram sent (%d msg%s)", len(chunks), " + html" if attach_html else "")


def send_test():
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    missing = [k for k, v in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", chat_id)) if not v]
    if missing:
        print(f"Missing required environment variable(s): {', '.join(missing)}", file=sys.stderr)
        raise SystemExit(1)

    data_file = Path(__file__).resolve().parent / "data" / "listings.json"
    records = list(json.loads(data_file.read_text(encoding="utf-8")).values()) if data_file.exists() else []
    all_items = [_record_ns(r) for r in records]
    all_items.sort(key=lambda r: (0 if r.group == "core" else 1, r.matched, -(r.year or 0), r.price or 10**9))

    core_n = sum(1 for r in all_items if r.group == "core")
    sim_n = len(all_items) - core_n

    core_recs = [r for r in all_items if r.group == "core"]
    pool = list(core_recs if core_recs else all_items)
    pool.sort(key=lambda r: r.updated or "", reverse=True)
    samples = pool[:3]

    now_hkt = datetime.now(HKT)
    page_url = _page_url(os.environ.get("REPORT_URL") or "", now_hkt)

    header_lines = [
        "✅ <b>Telegram 測試成功！</b>",
        "每日香港時間 09:00 會自動推送 28car 私人賣車新盤同減價。",
        f"現時已收錄: {len(all_items)} 個 (主要 {core_n} / 相近 {sim_n})",
    ]
    if page_url:
        header_lines.append(f'🌐 <a href="{html.escape(page_url, quote=True)}">打開完整互動網頁（搜尋／篩選／排序）</a>')
    else:
        header_lines.append(f"📋 完整車盤（{len(all_items)} 個）已附喺下方 HTML 檔。")

    blocks = [_line(r, "🚗 ") for r in samples]
    for text in _chunks("\n".join(header_lines), blocks):
        _send(token, chat_id, text, strict=True)

    if not page_url:
        html_bytes = report.html_report(all_items, now_hkt).encode("utf-8")
        time.sleep(1.2)
        _send_document(
            token,
            chat_id,
            html_bytes,
            f"28car_{now_hkt:%Y-%m-%d}.html",
            caption=f"📋 28car 一星期內完整列表 {now_hkt:%Y-%m-%d}（{len(all_items)} 個：主要 {core_n} / 相近 {sim_n}）",
            strict=True,
        )
    log.info("test telegram sent (%d sample listings%s)", len(samples), "" if page_url else " + html")
    print(f"Test Telegram message sent successfully ({len(samples)} sample listings).")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if "--test" in sys.argv[1:]:
        send_test()
    else:
        print("Usage: python notify.py --test", file=sys.stderr)
        raise SystemExit(2)
