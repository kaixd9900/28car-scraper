"""Markdown / HTML 報告。"""
from __future__ import annotations

import html


def _money(v) -> str:
    return f"${v:,}" if v else ""


def _upd(r) -> str:
    return r.updated[5:16].replace("T", " ") if r.updated else ""


def markdown(results, now) -> str:
    out = [
        f"# 28car 私人賣車 — 一星期內 ({now:%Y-%m-%d %H:%M} HKT)",
        "",
        f"共 {len(results)} 個盤。🆕 = 今次第一次見到。[CSV](latest.csv) · [HTML](report.html)",
        "",
    ]
    for group, title in (("core", "主要目標"), ("similar", "相近車款")):
        rows = [r for r in results if r.group == group]
        if not rows:
            continue
        out += [f"## {title} ({len(rows)})", "",
                "| 車款 | 型號 | 年份 | 售價 | 里數 | 更新 | 聯絡 | 簡評 |",
                "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            esc = lambda s: (s or "").replace("|", "/").replace("\n", " ")
            summ = esc(r.summary)
            summ = summ if len(summ) <= 60 else summ[:60] + "…"
            price = _money(r.price)
            if r.original_price:
                price += f" ~~{_money(r.original_price)}~~"
            out.append(
                f"| {'🆕 ' if r.is_new else ''}{esc(r.matched)} | [{esc(r.model)}]({r.url}) | {r.year or ''} "
                f"| {price} | {esc(r.mileage)} | {_upd(r)} | {esc(r.contact)} | {summ} |"
            )
        out.append("")
    return "\n".join(out)


def html_report(results, now) -> str:
    rows = []
    for r in results:
        e = html.escape
        photo = f'<img src="{e(r.photo)}" loading="lazy">' if r.photo else ""
        orig = f'<s>{_money(r.original_price)}</s>' if r.original_price else ""
        rows.append(
            f'<tr data-g="{r.group}"><td>{photo}</td>'
            f'<td>{"<span class=new>NEW</span> " if r.is_new else ""}{e(r.matched)}'
            f'<br><a href="{e(r.url)}" target="_blank">{e(r.make)} {e(r.model)}</a></td>'
            f'<td data-v="{r.year or 0}">{r.year or ""}</td>'
            f'<td data-v="{r.price or 0}">{_money(r.price)}<br>{orig}</td>'
            f'<td>{e(r.mileage)}</td><td data-v="{e(r.updated)}">{_upd(r)}</td>'
            f'<td>{e(r.contact)}</td><td class=s>{e(r.summary)}</td></tr>'
        )
    return f"""<!doctype html><html lang="zh-HK"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>28car 私人賣車 {now:%Y-%m-%d}</title>
<style>
body{{font-family:system-ui,-apple-system,"Noto Sans TC",sans-serif;margin:16px;background:#f6f7f9;color:#222}}
h1{{font-size:20px}} .bar{{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}}
input,select{{padding:6px 8px;border:1px solid #ccc;border-radius:6px}}
table{{border-collapse:collapse;width:100%;background:#fff;font-size:14px}}
th,td{{border-bottom:1px solid #e5e5e5;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#24364b;color:#fff;cursor:pointer;position:sticky;top:0}}
img{{width:110px;border-radius:4px}} .s{{max-width:380px;color:#555}}
.new{{background:#e53935;color:#fff;border-radius:4px;padding:0 4px;font-size:11px}}
s{{color:#999}}
</style></head><body>
<h1>28car 私人賣車庫 — 一星期內 ({now:%Y-%m-%d %H:%M} HKT) · {len(results)} 個盤</h1>
<div class="bar"><input id="q" placeholder="搜尋 型號 / 簡評…" oninput="f()">
<select id="g" onchange="f()"><option value="">全部</option><option value="core">主要目標</option><option value="similar">相近車款</option></select></div>
<table id="t"><thead><tr><th>相</th><th>車款</th><th>年份</th><th>售價</th><th>里數</th><th>更新</th><th>聯絡</th><th>簡評</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<script>
function f(){{const q=document.getElementById('q').value.toLowerCase(),g=document.getElementById('g').value;
document.querySelectorAll('#t tbody tr').forEach(tr=>{{tr.style.display=(!g||tr.dataset.g==g)&&tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
document.querySelectorAll('#t th').forEach((th,i)=>th.onclick=()=>{{const tb=document.querySelector('#t tbody');
const rs=[...tb.rows],asc=th.dataset.asc!=='1';th.dataset.asc=asc?'1':'0';
const v=r=>{{const c=r.cells[i];return c.dataset.v!==undefined?(isNaN(c.dataset.v)?c.dataset.v:+c.dataset.v):c.innerText}};
rs.sort((a,b)=>(v(a)>v(b)?1:v(a)<v(b)?-1:0)*(asc?1:-1)).forEach(r=>tb.appendChild(r))}});
</script></body></html>"""
