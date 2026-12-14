"""Telegram 推送: 新盤 + 減價。冇設定 secret 就自動略過。"""
from __future__ import annotations

import html
import logging
import os
import time

import requests

log = logging.getLogger("28car.notify")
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


def _send(token: str, chat_id: str, text: str):
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"},
        timeout=30,
    )
    if not r.ok:
        log.warning("telegram error %s: %s", r.status_code, r.text[:300])


def telegram(results, new, drops, now):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        log.info("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set, skip notify")
        return

    date = now.strftime("%Y-%m-%d")
    core_n = sum(1 for r in results if r.group == "core")
    header = (
        f"🚗 <b>28car 私人賣車 {date}</b>\n"
        f"一星期內符合: {len(results)} 個 (主要 {core_n} / 相近 {len(results) - core_n})\n"
        f"🆕 新盤 {len(new)} · ⬇️ 減價 {len(drops)}"
    )
    report_url = os.environ.get("REPORT_URL")
    if report_url:
        header += f'\n<a href="{html.escape(report_url, quote=True)}">完整列表</a>'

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
        more = f"… 另外仲有 {len(items) - MAX_ITEMS} 個新盤/減價，請睇完整列表。"
        if report_url:
            more += f'\n<a href="{html.escape(report_url, quote=True)}">打開完整列表</a>'
        blocks.append(more)
    if not blocks:
        blocks.append("今日冇新盤 / 減價。")

    chunks = list(_chunks(header, blocks))
    for i, text in enumerate(chunks):
        if i > 0:
            time.sleep(1.2)
        _send(token, chat_id, text)
    log.info("telegram sent (%d msg)", len(chunks))
