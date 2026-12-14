"""Markdown / HTML 報告。"""
from __future__ import annotations

from collections import Counter
import html
import re

PHONE_RE = re.compile(r"(?<!\d)(\d{8})(?!\d)")


def _money(v) -> str:
    return f"${v:,}" if v else ""


def _upd(r) -> str:
    return r.updated[5:16].replace("T", " ") if r.updated else ""


def _contact_html(contact: str) -> str:
    escaped = html.escape(contact or "")
    return PHONE_RE.sub(r'<a class="tel" href="tel:\1">\1</a>', escaped)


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
    e = html.escape
    counts = Counter(r.matched for r in results if r.matched)
    group_map = {}
    for r in results:
        if r.matched and r.matched not in group_map:
            group_map[r.matched] = r.group
    model_opts = "".join(
        f'<option value="{e(m)}">{e(m)} ({counts[m]})</option>'
        for m in sorted(counts, key=lambda name: (0 if group_map.get(name) == "core" else 1, name))
    )

    rows = []
    for idx, r in enumerate(results):
        photo = f'<img src="{e(r.photo)}" loading="lazy" onerror="this.style.display=\'none\'">' if r.photo else ""
        orig = f' <s>{_money(r.original_price)}</s>' if r.original_price else ""
        badge = '<span class="new">NEW</span> ' if r.is_new else ""
        grp_tag = '<span class="tag core">主要</span>' if r.group == "core" else '<span class="tag sim">相近</span>'
        rows.append(
            f'<tr data-g="{e(r.group)}" data-m="{e(r.matched)}" data-idx="{idx}" '
            f'data-year="{r.year or 0}" data-price="{r.price or 0}" data-upd="{e(r.updated)}">'
            f'<td class="c-photo">{photo}</td>'
            f'<td class="c-title">{badge}{grp_tag} <span class="mname">{e(r.matched)}</span>'
            f'<br><a class="carlink" href="{e(r.url)}" target="_blank" rel="noopener">{e(r.make)} {e(r.model)}</a></td>'
            f'<td class="c-year" data-label="年份" data-v="{r.year or 0}">{r.year or ""}</td>'
            f'<td class="c-price" data-label="售價" data-v="{r.price or 0}"><span class="pr">{_money(r.price)}</span>{orig}</td>'
            f'<td class="c-mile" data-label="里數">{e(r.mileage)}</td>'
            f'<td class="c-upd" data-label="更新" data-v="{e(r.updated)}">{_upd(r)}</td>'
            f'<td class="c-contact" data-label="聯絡">{_contact_html(r.contact)}</td>'
            f'<td class="c-sum" data-label="簡評">{e(r.summary)}</td>'
            f'</tr>'
        )

    total = len(results)
    return f"""<!doctype html><html lang="zh-HK"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer">
<title>28car 私人賣車 {now:%Y-%m-%d}</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:system-ui,-apple-system,"Noto Sans TC",sans-serif;margin:16px;background:#f4f6f9;color:#1f2937}}
h1{{font-size:19px;margin:0 0 10px}}
.bar{{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:8px 0 12px}}
input,select,button{{padding:8px 10px;border:1px solid #d1d5db;border-radius:8px;background:#fff;font-size:14px}}
button{{cursor:pointer;color:#374151;font-weight:600}}
button:hover{{background:#e5e7eb}}
#q{{flex:1 1 200px;min-width:160px}}
#cnt{{font-size:13px;color:#4b5563;font-weight:600;margin-left:auto}}
table{{border-collapse:collapse;width:100%;background:#fff;font-size:14px;border-radius:10px;overflow:hidden}}
th,td{{border-bottom:1px solid #e5e7eb;padding:8px 10px;text-align:left;vertical-align:top}}
th{{background:#1e3a5f;color:#fff;cursor:pointer;position:sticky;top:0;white-space:nowrap}}
img{{width:112px;height:auto;border-radius:6px;display:block}}
.c-sum{{max-width:380px;color:#4b5563;line-height:1.45}}
.c-price .pr{{font-weight:700;color:#111827}}
.new{{background:#dc2626;color:#fff;border-radius:4px;padding:1px 5px;font-size:11px;font-weight:700}}
.tag{{display:inline-block;border-radius:4px;padding:1px 5px;font-size:11px;font-weight:600}}
.tag.core{{background:#dbeafe;color:#1d4ed8}}
.tag.sim{{background:#f3f4f6;color:#4b5563}}
.mname{{font-size:12px;color:#6b7280}}
.carlink{{font-weight:600;color:#0f4c81;text-decoration:none}}
.carlink:hover{{text-decoration:underline}}
a.tel{{color:#047857;font-weight:600;text-decoration:none}}
s{{color:#9ca3af;font-size:12px}}
@media (max-width: 768px){{
  body{{margin:10px}}
  h1{{font-size:16px}}
  .bar{{position:sticky;top:0;z-index:10;background:#f4f6f9;padding:8px 0;margin:0 0 8px;border-bottom:1px solid #e5e7eb}}
  input,select,button{{font-size:16px}}
  #q{{flex:1 1 100%}}
  #g,#m,#s{{flex:1 1 calc(50% - 4px);min-width:120px}}
  #rst{{padding:6px 12px;font-size:14px}}
  #cnt{{margin-left:auto}}
  table,tbody,tr,td{{display:block;width:100%}}
  table{{background:transparent}}
  thead{{display:none}}
  tbody tr{{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:12px;margin:0 0 12px;box-shadow:0 1px 3px rgba(0,0,0,.06)}}
  td{{border:none;padding:3px 0}}
  td:empty{{display:none}}
  .c-photo{{margin-bottom:8px}}
  .c-photo img{{width:100%;max-width:260px;max-height:190px;object-fit:cover;border-radius:8px}}
  .c-title{{font-size:16px;line-height:1.35;margin-bottom:4px}}
  .c-price .pr{{font-size:18px;color:#b91c1c}}
  td[data-label]:not(.c-sum)::before{{content:attr(data-label) "：";color:#6b7280;font-size:13px}}
  .c-sum{{max-width:none;margin-top:6px;padding-top:6px;border-top:1px dashed #e5e7eb;font-size:13px}}
}}
</style></head><body>
<h1>28car 私人賣車庫 — 一星期內 ({now:%Y-%m-%d %H:%M} HKT)</h1>
<div class="bar">
  <input id="q" type="search" placeholder="搜尋 型號 / 簡評 / 聯絡…" oninput="f()">
  <select id="g" onchange="f()"><option value="">全部組別</option><option value="core">主要目標</option><option value="similar">相近車款</option></select>
  <select id="m" onchange="f()"><option value="">全部車款</option>{model_opts}</select>
  <select id="s" onchange="sortRows()">
    <option value="default">預設排序</option>
    <option value="upd_desc">最新更新</option>
    <option value="price_asc">價錢：低至高</option>
    <option value="price_desc">價錢：高至低</option>
    <option value="year_desc">年份：新至舊</option>
  </select>
  <button type="button" id="rst" onclick="resetAll()">重設</button>
  <span id="cnt">顯示 {total} / {total} 個盤</span>
</div>
<table id="t"><thead><tr><th>相</th><th>車款</th><th>年份</th><th>售價</th><th>里數</th><th>更新</th><th>聯絡</th><th>簡評</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<script>
const total={total};
const allRows=[...document.querySelectorAll('#t tbody tr')];
allRows.forEach(tr=>{{tr._t=tr.textContent.toLowerCase();}});
function f(){{
  const q=document.getElementById('q').value.trim().toLowerCase(),
        g=document.getElementById('g').value,
        m=document.getElementById('m').value;
  let shown=0;
  allRows.forEach(tr=>{{
    const ok=(!g||tr.dataset.g===g)&&(!m||tr.dataset.m===m)&&(!q||tr._t.includes(q));
    tr.style.display=ok?'':'none';
    if(ok)shown++;
  }});
  document.getElementById('cnt').textContent='顯示 '+shown+' / '+total+' 個盤';
}}
function sortRows(){{
  const mode=document.getElementById('s').value,tb=document.querySelector('#t tbody'),rs=[...tb.rows];
  rs.sort((a,b)=>{{
    if(mode==='default') return (+a.dataset.idx)-(+b.dataset.idx);
    if(mode==='upd_desc') return b.dataset.upd.localeCompare(a.dataset.upd);
    if(mode==='price_asc'){{
      const pa=+a.dataset.price||1e12, pb=+b.dataset.price||1e12;
      return pa-pb;
    }}
    if(mode==='price_desc') return (+b.dataset.price)-(+a.dataset.price);
    if(mode==='year_desc') return (+b.dataset.year)-(+a.dataset.year);
    return 0;
  }}).forEach(r=>tb.appendChild(r));
}}
function resetAll(){{
  document.getElementById('q').value='';
  document.getElementById('g').value='';
  document.getElementById('m').value='';
  document.getElementById('s').value='default';
  sortRows();
  f();
}}
document.querySelectorAll('#t th').forEach((th,i)=>th.onclick=()=>{{
  const tb=document.querySelector('#t tbody'),rs=[...tb.rows],asc=th.dataset.asc!=='1';
  th.dataset.asc=asc?'1':'0';
  const v=r=>{{const c=r.cells[i];return c.dataset.v!==undefined?(isNaN(c.dataset.v)?c.dataset.v:+c.dataset.v):c.textContent}};
  rs.sort((a,b)=>(v(a)>v(b)?1:v(a)<v(b)?-1:0)*(asc?1:-1)).forEach(r=>tb.appendChild(r));
}});
f();
</script></body></html>"""
