# -*- coding: utf-8 -*-
"""生成每日《自动获客待发清单》独立 HTML（双击即可打开，含 mailto / WhatsApp 一键发送链接）。"""
import html
import os
import urllib.parse
from datetime import date

from core import OUTPUT_DIR, STEP_LABEL, daily_queue, load_leads


def mailto(lead, step):
    d = (lead.get("drafts") or {}).get(step) or {}
    to = (lead.get("emails") or [""])[0]
    q = urllib.parse.urlencode({"subject": d.get("subject", ""), "body": d.get("body", "")}, quote_via=urllib.parse.quote)
    return "mailto:%s?%s" % (urllib.parse.quote(to, safe="@.+-_"), q)


def wa_link(lead):
    num = lead.get("whatsapp") or ""
    if not num:
        return ""
    return "https://wa.me/%s?text=%s" % (num, urllib.parse.quote(lead.get("whatsapp_msg") or ""))


def _row(lead, step, due=None):
    e = html.escape
    d = (lead.get("drafts") or {}).get(step) or {}
    email = (lead.get("emails") or ["—"])[0]
    wa = wa_link(lead)
    return f"""
<tr>
 <td><b>{e(lead.get('company') or lead.get('domain'))}</b><br><a href="{e(lead.get('website') or '')}" target="_blank">{e(lead.get('domain',''))}</a></td>
 <td>{e(lead.get('country') or '?')}</td>
 <td><span class="g g{e(lead.get('grade',''))}">{e(lead.get('grade',''))}</span> {lead.get('score',0)}</td>
 <td>{e(STEP_LABEL.get(step, step))}{('<br><small>到期 ' + due.isoformat() + '</small>') if due else ''}</td>
 <td>{e(email)}</td>
 <td><details><summary>{e(d.get('subject',''))}</summary><pre>{e(d.get('body',''))}</pre></details><small>{e(lead.get('reason',''))}</small></td>
 <td class="act">{f'<a class="btn" href="{e(mailto(lead, step))}">✉️ 发邮件</a>' if lead.get('emails') else ''}
  {f'<a class="btn wa" target="_blank" href="{e(wa)}">💬 WhatsApp</a>' if wa else ''}</td>
</tr>"""


def write_daily_report(cfg):
    leads = load_leads()
    followups, fresh = daily_queue(leads, cfg)
    today = date.today().isoformat()
    rows_f = "".join(_row(l, s, d) for l, s, d in followups) or '<tr><td colspan="7">今日无到期跟进 ✅</td></tr>'
    rows_n = "".join(_row(l, "d0") for l in fresh) or '<tr><td colspan="7">暂无新首封草稿</td></tr>'
    total = len(leads)
    qualified = sum(1 for l in leads if l.get("grade") in ("S", "A", "B"))
    sent = sum(1 for l in leads if any(t.get("step") == "d0" for t in l.get("touches", [])))
    replied = sum(1 for l in leads if l.get("status") == "replied")
    doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>ANJIA 自动获客待发清单 {today}</title>
<style>body{{font-family:-apple-system,"PingFang SC",sans-serif;margin:24px;color:#2f2820;background:#faf6ee}}
h1{{font-size:20px}}h2{{font-size:15px;margin-top:28px}}table{{width:100%;border-collapse:collapse;background:#fffdf8;font-size:12px}}
td,th{{border:1px solid #e5dccb;padding:8px;vertical-align:top;text-align:left}}th{{background:#f4eee1}}
pre{{white-space:pre-wrap;background:#f4eee1;padding:8px;border-radius:6px;max-width:520px}}
.btn{{display:inline-block;margin:2px 0;padding:5px 10px;border-radius:8px;background:#9c6e32;color:#fff;text-decoration:none;font-weight:600}}
.wa{{background:#4c7c59}}.act{{white-space:nowrap}}.kpi{{display:flex;gap:12px;flex-wrap:wrap}}.kpi div{{background:#fffdf8;border:1px solid #e5dccb;border-radius:10px;padding:10px 16px}}
.g{{display:inline-block;padding:1px 7px;border-radius:9px;font-weight:700;background:#ece3d2}}.gS{{background:#f6ecda;color:#845b26}}.gA,.gB{{background:#d1fae5;color:#047857}}.gC{{background:#fef3c7;color:#92400e}}
small{{color:#6e6253}}</style></head><body>
<h1>🚀 ANJIA 自动获客 · 今日待发清单（{today}）</h1>
<div class="kpi"><div>线索池 <b>{total}</b></div><div>合格 S/A/B <b>{qualified}</b></div><div>已触达 <b>{sent}</b></div><div>已回复 <b>{replied}</b></div>
<div>今日跟进 <b>{len(followups)}</b></div><div>今日新首封 <b>{len(fresh)}</b></div></div>
<p><small>发送后请回到工作台「🚀 自动获客」页点 ✓ 标记已发，系统会自动排期第 3/7/14 天跟进。建议每天首封不超过 {cfg['limits'].get('daily_send_cap',30)} 封，分散时段发送。</small></p>
<h2>⏰ 到期跟进（优先处理）</h2><table><tr><th>公司</th><th>国家</th><th>级/分</th><th>步骤</th><th>邮箱</th><th>草稿</th><th>发送</th></tr>{rows_f}</table>
<h2>✉️ 新客户首封（按分数排序）</h2><table><tr><th>公司</th><th>国家</th><th>级/分</th><th>步骤</th><th>邮箱</th><th>草稿</th><th>发送</th></tr>{rows_n}</table>
</body></html>"""
    path = os.path.join(OUTPUT_DIR, "daily_%s.html" % today)
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    with open(os.path.join(OUTPUT_DIR, "latest.html"), "w", encoding="utf-8") as f:
        f.write(doc)
    return path
