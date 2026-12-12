# -*- coding: utf-8 -*-
"""ANJIA 自动获客流水线
搜索发现 → 去重/黑名单 → 抓取官网(首页+联系页) → 提取邮箱/电话/WhatsApp
→ 规则评分 (+ Gemini AI 背调评分) → 生成首封 + 第3/7/14天跟进草稿 → 写入线索库 → 输出每日待发清单
"""
import base64
import concurrent.futures
import csv
import gzip
import html
import io
import json
import os
import random
import re
import shutil
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

from core import (INBOX_DIR, INBOX_DONE_DIR, URLS_PATH, guess_country, is_blacklisted, load_config,
                  load_leads, load_state, market_of, norm_domain, now_str, save_leads, save_state, today_str,
                  _lock)
import drafts as D

_GEMINI_SEM = threading.Semaphore(3)

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/128.0 Safari/537.36")
_SSL = ssl.create_default_context()
_SSL_LOOSE = ssl.create_default_context()
_SSL_LOOSE.check_hostname = False
_SSL_LOOSE.verify_mode = ssl.CERT_NONE


# ===========================================================================
# HTTP
# ===========================================================================
def http_get(url, timeout=12, max_bytes=1_500_000):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "en,es;q=0.8,pt;q=0.6", "Accept-Encoding": "gzip"})
    for ctx in (_SSL, _SSL_LOOSE):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                ctype = r.headers.get("Content-Type", "")
                if "html" not in ctype and "text" not in ctype and ctype:
                    return r.geturl(), ""
                raw = r.read(max_bytes)
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                cs = "utf-8"
                m = re.search(r"charset=([\w-]+)", ctype)
                if m:
                    cs = m.group(1)
                return r.geturl(), raw.decode(cs, errors="replace")
        except ssl.SSLError:
            continue
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                continue
            raise
    return url, ""


def http_json(url, payload=None, headers=None, timeout=40):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    h = {"Content-Type": "application/json", "User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError("HTTP %s: %s" % (e.code, body))


# ===========================================================================
# 1. 搜索发现
# ===========================================================================
def search(query, cfg, log):
    api = cfg["api"]
    num = int(cfg["limits"].get("results_per_query", 10))
    out = []
    if api.get("search_provider") == "google_cse" and api.get("google_cse_key") and api.get("google_cse_cx"):
        params = {"key": api["google_cse_key"], "cx": api["google_cse_cx"], "q": query["q"],
                  "num": min(num, 10), "gl": query.get("gl", ""), "hl": query.get("hl", "")}
        res = http_json("https://www.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(params))
        for it in res.get("items", []):
            out.append({"url": it.get("link"), "title": it.get("title", ""), "snippet": it.get("snippet", "")})
    elif api.get("serper_key"):
        payload = {"q": query["q"], "num": num}
        if query.get("gl"):
            payload["gl"] = query["gl"]
        if query.get("hl"):
            payload["hl"] = query["hl"]
        res = http_json("https://google.serper.dev/search", payload, {"X-API-KEY": api["serper_key"]})
        for it in res.get("organic", []):
            out.append({"url": it.get("link"), "title": it.get("title", ""), "snippet": it.get("snippet", "")})
        for it in res.get("places", []) or []:
            if it.get("website"):
                out.append({"url": it["website"], "title": it.get("title", ""), "snippet": it.get("address", ""),
                            "phone": it.get("phoneNumber", "")})
    else:
        log("⚠️ 未配置搜索 API Key（Serper 或 Google CSE），跳过搜索步骤")
        return None
    return out


def pick_queries(cfg, state):
    enabled = {k for k, v in cfg.get("markets", {}).items() if v.get("enabled", True)}
    pool = [q for q in cfg.get("queries", []) if q.get("market") in enabled and q.get("q")]
    if not pool:
        return []
    n = min(int(cfg["limits"].get("queries_per_run", 8)), len(pool))
    cur = int(state.get("query_cursor", 0)) % len(pool)
    picked = [pool[(cur + i) % len(pool)] for i in range(n)]
    state["query_cursor"] = (cur + n) % len(pool)
    return picked


# ===========================================================================
# 2. 官网抓取与联系方式提取
# ===========================================================================
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,120}\.[A-Za-z]{2,12}")
OBF_RE = re.compile(r"([A-Za-z0-9._%+\-]{1,64})\s*(?:\[at\]|\(at\)|\{at\}| at )\s*([A-Za-z0-9\-]+(?:\s*(?:\[dot\]|\(dot\)|\.| dot )\s*[A-Za-z0-9\-]+)+)", re.I)
BAD_EMAIL_PARTS = ("example.", "sentry", "wixpress", "domain.com", "email.com", "yourdomain", "@2x", ".png", ".jpg",
                   ".jpeg", ".gif", ".webp", ".svg", "godaddy", "cloudflare", "schema.org", "w3.org", "u003e",
                   "noreply", "no-reply", "nombre@", "name@", "user@", "test@", "@sentry", "jquery")
WA_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp\.com/send/?\?phone=)(\+?\d{8,15})")
PHONE_RE = re.compile(r"(?:tel:|\+)\s?(\d[\d\s\-().]{7,18}\d)")
CONTACT_HINTS = ("contact", "contacto", "contato", "kontakt", "contatti", "contactez", "about", "nosotros",
                 "quienes", "empresa", "about-us", "sobre", "ueber-uns", "uber-uns", "impressum", "lien-he")
EMAIL_PRIORITY = ("compras", "purchas", "procurement", "import", "ventas", "sales", "vendas", "comercial",
                  "info", "contact", "contacto", "contato", "office", "admin", "hello", "kontakt")


def html_to_text(h):
    h = re.sub(r"(?is)<(script|style|noscript|svg|iframe)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?s)<!--.*?-->", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", h)
    t = re.sub(r"<[^>]+>", " ", h)
    t = html.unescape(t)
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()


def extract_emails(raw_html, domain):
    found = set()
    src = html.unescape(raw_html)
    for m in re.findall(r"mailto:([^\"'?>\s]+)", src, re.I):
        found.add(urllib.parse.unquote(m).strip().lower())
    for m in EMAIL_RE.findall(src):
        found.add(m.strip().lower())
    for user, dom in OBF_RE.findall(html_to_text(src)):
        dom = re.sub(r"\s*(?:\[dot\]|\(dot\)| dot )\s*", ".", dom, flags=re.I).replace(" ", "")
        found.add((user + "@" + dom).lower())
    clean = []
    for e in found:
        e = e.strip(".,;:")
        if not EMAIL_RE.fullmatch(e) or any(b in e for b in BAD_EMAIL_PARTS):
            continue
        clean.append(e)

    def rank(e):
        local, _, dom = e.partition("@")
        same = 0 if (domain and (dom == domain or dom.endswith("." + domain) or domain.endswith(dom))) else 1
        pri = next((i for i, p in enumerate(EMAIL_PRIORITY) if p in local), len(EMAIL_PRIORITY))
        return (same, pri, len(e))
    return sorted(set(clean), key=rank)[:5]


def extract_contacts(raw_html):
    src = html.unescape(raw_html)
    was = list(dict.fromkeys(re.sub(r"\D", "", w) for w in WA_RE.findall(src)))
    phones = []
    for p in PHONE_RE.findall(src):
        digits = re.sub(r"\D", "", p)
        if 8 <= len(digits) <= 15 and digits not in phones:
            phones.append(digits)
    return was[:2], phones[:3]


def find_contact_links(raw_html, base_url, domain):
    links = []
    for href in re.findall(r"href=[\"']([^\"'#]+)[\"']", raw_html, re.I):
        low = href.lower()
        if any(h in low for h in CONTACT_HINTS) and not low.startswith(("mailto:", "tel:", "javascript:")):
            full = urllib.parse.urljoin(base_url, href)
            if norm_domain(full) == domain and full not in links:
                links.append(full)
    links.sort(key=lambda u: 0 if re.search(r"conta|kontakt", u.lower()) else 1)
    return links[:2]


def meta(raw_html, name):
    m = re.search(r"<meta[^>]+(?:name|property)=[\"']%s[\"'][^>]*content=[\"']([^\"']*)" % re.escape(name), raw_html, re.I) \
        or re.search(r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*(?:name|property)=[\"']%s[\"']" % re.escape(name), raw_html, re.I)
    return html.unescape(m.group(1)).strip() if m else ""


def detect_lang(raw_html, text):
    m = re.search(r"<html[^>]+lang=[\"']([a-zA-Z]{2})", raw_html)
    if m:
        return m.group(1).lower()
    low = " " + text[:3000].lower() + " "
    scores = {
        "es": sum(low.count(w) for w in (" de la ", " y ", " para ", " nuestros ", " empresa ", " productos ")),
        "pt": sum(low.count(w) for w in (" e ", " para ", " nossos ", " produtos ", " empresa ", " ção")),
        "en": sum(low.count(w) for w in (" the ", " and ", " our ", " products ", " with ")),
        "de": sum(low.count(w) for w in (" und ", " der ", " die ", " unsere ")),
        "fr": sum(low.count(w) for w in (" et ", " les ", " nos ", " pour ")),
    }
    return max(scores, key=scores.get) if any(scores.values()) else "en"


def pick_company_name(title, site_name, domain):
    """从 <title> 各段 / og:site_name 中挑选与域名最接近的一段作为公司名。"""
    root = re.sub(r"[^a-z0-9]", "", domain.split(".")[0].lower())
    cands = [s.strip() for s in re.split(r"\s+[\|\-–—·:»]\s+", title or "") if s.strip()]
    if site_name:
        cands.insert(0, site_name.strip())

    def sim(s):
        k = re.sub(r"[^a-z0-9]", "", s.lower())
        if not k:
            return 0
        if k in root or root in k:
            return 100 - abs(len(k) - len(root))
        common = sum(1 for w in re.findall(r"[a-z0-9]{3,}", s.lower()) if w in root)
        return common * 10
    best = max(cands, key=sim) if cands else ""
    if not best or sim(best) == 0:
        best = root.capitalize() if root else domain
    return best[:90]


def enrich(lead, cfg, log):
    """抓取官网首页与 1-2 个联系页，补全公司名、简介、邮箱、电话、WhatsApp。"""
    url = lead.get("website") or ("https://" + lead["domain"])
    if not re.match(r"^https?://", url):
        url = "https://" + url
    timeout = int(cfg["limits"].get("fetch_timeout", 12))
    try:
        final_url, page = http_get(url, timeout)
    except Exception as e:
        try:
            final_url, page = http_get(url.replace("https://", "http://"), timeout)
        except Exception:
            lead["fetch_error"] = str(e)[:160]
            return lead
    if not page:
        lead["fetch_error"] = "empty page"
        return lead
    lead["website"] = final_url
    pages = [page]
    for link in find_contact_links(page, final_url, lead["domain"]):
        try:
            time.sleep(0.4)
            _, p = http_get(link, timeout)
            if p:
                pages.append(p)
        except Exception:
            pass
    allhtml = "\n".join(pages)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    title = html.unescape(title.group(1)).strip() if title else ""
    site_name = meta(page, "og:site_name")
    desc = meta(page, "description") or meta(page, "og:description")
    text = html_to_text(page)
    if not lead.get("company"):
        lead["company"] = pick_company_name(title, site_name, lead["domain"])
    lead["title"] = title[:200]
    lead["description"] = (desc or lead.get("snippet") or "")[:400]
    lead["page_text"] = text[:3500]
    lead["lang"] = detect_lang(page, text)
    emails = extract_emails(allhtml, lead["domain"])
    if emails:
        lead["emails"] = list(dict.fromkeys((lead.get("emails") or []) + emails))[:5]
    was, phones = extract_contacts(allhtml)
    if was and not lead.get("whatsapp"):
        lead["whatsapp"] = was[0]
    if phones:
        lead["phones"] = list(dict.fromkeys((lead.get("phones") or []) + phones))[:3]
    lead.pop("fetch_error", None)
    return lead


# ===========================================================================
# 3. 评分：本地规则 + Gemini AI
# ===========================================================================
COMPETITOR = ("anping", "hebei", "made in china", "china factory", "chinese manufacturer", "wire mesh factory in china",
              "freight", "forwarder", "logistics", "shipping agent", "customs broker", "货代", "物流")
BUYER = ("importer", "importador", "importadora", "import", "distributor", "distribuidor", "distribuidora",
         "wholesale", "wholesaler", "mayorista", "atacado", "atacadista", "großhandel", "grosshandel", "négoce",
         "grossiste", "groothandel", "hurtownia", "grosir", "contractor", "contracting", "contratista",
         "trading", "ferretería", "ferreteria", "ferragens", "hardware", "building materials", "materiales de construcción",
         "materiais de construção", "baustoff", "construction", "mining", "minería", "mineração", "agro", "rural supplies",
         "farm supplies", "installation", "instalación", "perimeter", "security", "seguridad")
PRODUCT = ("wire mesh", "welded mesh", "malla", "gavion", "gabion", "gaviones", "gabionen", "razor wire", "concertina",
           "barbed wire", "púas", "puas", "arame", "farpado", "tela soldada", "alambre", "alambrado", "fence", "fencing",
           "cerca", "cerco", "cercas", "zaun", "doppelstab", "clôture", "grillage", "hekwerk", "ogrodzen", "recinzion",
           "358", "anti climb", "anti-climb", "hexagonal", "chicken wire", "kawat", "nails", "clavos", "pregos",
           "field fence", "euro fence", "panel", "posts", "postes")
RETAIL = ("add to cart", "añadir al carrito", "adicionar ao carrinho", "in den warenkorb", "shopping cart",
          "free shipping", "envío gratis")


def rule_score(lead):
    text = " ".join([lead.get("company", ""), lead.get("title", ""), lead.get("description", ""),
                     lead.get("snippet", ""), lead.get("page_text", "")[:2500], lead.get("note", "")]).lower()
    reasons = []
    if lead.get("fetch_error") and not lead.get("page_text") and not lead.get("note") and not lead.get("emails"):
        return {"grade": "D", "score": 5, "reason": "官网无法访问：%s" % lead["fetch_error"][:60]}
    if re.search(r"\b404\b|not found|page not found|página no encontrada|domain (is )?for sale|parked", lead.get("title", "").lower()):
        return {"grade": "D", "score": 5, "reason": "网页失效/域名停放"}
    if any(w in text for w in COMPETITOR[:6]) or lead.get("domain", "").endswith(".cn"):
        return {"grade": "E", "score": 5, "reason": "疑似中国同行/工厂"}
    if any(w in text for w in COMPETITOR[6:]):
        return {"grade": "E", "score": 5, "reason": "货代/物流，非买家"}
    b = [w for w in BUYER if w in text]
    p = [w for w in PRODUCT if w in text]
    score = 20 + min(len(set(b)), 5) * 9 + min(len(set(p)), 6) * 6
    if b:
        reasons.append("买家信号: " + ", ".join(sorted(set(b))[:4]))
    if p:
        reasons.append("产品匹配: " + ", ".join(sorted(set(p))[:4]))
    if lead.get("emails"):
        score += 8
    else:
        reasons.append("未找到邮箱")
        score -= 10
    if lead.get("whatsapp"):
        score += 4
    if sum(text.count(w) for w in RETAIL) >= 2 and not any(w in text for w in ("wholesale", "mayorista", "distribuidor", "atacado")):
        score -= 15
        reasons.append("偏零售电商")
    score = max(0, min(100, score))
    grade = "S" if score >= 55 else ("C" if score >= 35 else "D")
    return {"grade": grade, "score": score, "reason": "；".join(reasons) or "信息不足"}


AI_PROMPT = """You are the senior export sales director of {brand} ({legal_name}), a Chinese wire mesh & fencing manufacturer.
Company facts: founded {founded}; {factory}; {certs}; {usp}. Websites: {websites}.
Products: welded wire mesh, hexagonal wire netting, gabion boxes & mattresses, razor/concertina & barbed wire,
358 anti-climb security fence, 3D/double-wire/euro fence panels, field fence, fence posts, galvanized wire, nails, window screens.

Evaluate this prospect discovered online and write outreach drafts.
PROSPECT:
- Domain: {domain}
- Company (guess): {company}
- Country (guess): {country}
- Search query used: {query}
- Title: {title}
- Meta description: {description}
- Website text (truncated): {page_text}

Grading rules (ANJIA OKKI standard):
- "S": real potential BUYER (importer / distributor / wholesaler / hardware chain / fencing or civil contractor / mining or agri supplier) that plausibly buys our products in container quantities.
- "C": legit business but weak/indirect fit (long-term nurture).
- "D": tiny retail shop, blog, directory, marketplace, no import potential, or website irrelevant.
- "E": competitor (manufacturer/exporter of wire mesh, especially Chinese), freight forwarder, logistics.
Score 0-100 = probability this is a good container-buyer fit.

Write drafts in the prospect's business language ({lang_hint}); if unsure use English. Rules for drafts:
- First email <= 110 words, specific hook from their website (products/projects/market), one clear question, no "We are a leading manufacturer" cliché, no attachments mention.
- Subject lines short (<= 7 words), not spammy, no ALL CAPS.
- Sign as {sender_name}, {brand}, WhatsApp +{whatsapp}.
- End the first email with a soft opt-out line (e.g. "If this isn't relevant, just let me know and I won't follow up.").
- Follow-ups: d3 = ask for specs (wire diameter, opening, size, qty, port) <= 60 words; d7 = value add (mixed-container saving / TÜV audit / case for their market) <= 70 words; d14 = polite breakup <= 45 words.

Return ONLY JSON with this exact schema:
{{"grade":"S|C|D|E","score":0,"company_name":"","country":"","buyer_type":"","products_interest":["..."],
"reason_cn":"中文一句话说明定级理由与切入点","contact_name":"",
"d0":{{"subject":"","body":""}},"d3":{{"subject":"","body":""}},"d7":{{"subject":"","body":""}},"d14":{{"subject":"","body":""}},
"whatsapp":"WhatsApp first message <= 40 words"}}"""


def gemini_json(prompt, cfg):
    api = cfg["api"]
    url = "%s/v1beta/models/%s:generateContent" % (api.get("gemini_base", "https://generativelanguage.googleapis.com").rstrip("/"),
                                                  api.get("gemini_model", "gemini-3.8-flash"))
    payload = {"contents": [{"parts": [{"text": prompt}]}],
               "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6}}
    res = http_json(url, payload, {"x-goog-api-key": api["gemini_key"]}, timeout=90)
    txt = res.get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
    txt = txt.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?|```$", "", txt).strip()
    return json.loads(txt)


LANG_NAME = {"es": "Spanish", "pt": "Portuguese", "en": "English", "de": "German", "fr": "French", "it": "Italian",
             "nl": "Dutch", "pl": "Polish", "id": "Indonesian", "vi": "Vietnamese", "ar": "English"}


def ai_score_and_draft(lead, cfg):
    c = cfg["company"]
    prompt = AI_PROMPT.format(
        brand=c["brand"], legal_name=c["legal_name"], founded=c["founded"], factory=c["factory"], certs=c["certs"],
        usp=c["usp"], websites=c["websites"], sender_name=c["sender_name"], whatsapp=c["whatsapp"],
        domain=lead.get("domain", ""), company=lead.get("company", ""), country=lead.get("country", ""),
        query=lead.get("query", ""), title=lead.get("title", ""), description=lead.get("description", ""),
        page_text=(lead.get("page_text") or lead.get("snippet") or lead.get("note", ""))[:3000],
        lang_hint=LANG_NAME.get(lead.get("lang", "en"), "English"))
    return gemini_json(prompt, cfg)


def qualify(lead, cfg, log, use_ai=True):
    rs = rule_score(lead)
    lead["rule_score"] = rs["score"]
    lead["grade"], lead["score"], lead["reason"] = rs["grade"], rs["score"], rs["reason"]
    lead["ai"] = False
    min_score = int(cfg["limits"].get("min_score_to_draft", 55))
    # 规则已判为同行/货代则不浪费 AI 配额
    if use_ai and cfg["api"].get("gemini_key") and rs["grade"] != "E":
        try:
            with _GEMINI_SEM:
                r = ai_score_and_draft(lead, cfg)
            lead["grade"] = r.get("grade", lead["grade"]) if r.get("grade") in list("SABCDE") else lead["grade"]
            lead["score"] = int(r.get("score", lead["score"]))
            lead["reason"] = r.get("reason_cn") or lead["reason"]
            if r.get("company_name"):
                lead["company"] = r["company_name"][:90]
            if r.get("country") and not lead.get("country"):
                lead["country"] = r["country"]
            lead["buyer_type"] = r.get("buyer_type", "")
            lead["products_interest"] = r.get("products_interest", [])[:6]
            if r.get("contact_name"):
                lead["contact"] = r["contact_name"]
            lead["ai"] = True
            if lead["grade"] not in ("D", "E") and lead["score"] >= min_score:
                lead["drafts"] = {k: r[k] for k in ("d0", "d3", "d7", "d14") if isinstance(r.get(k), dict)}
                lead["whatsapp_msg"] = r.get("whatsapp", "")
        except Exception as e:
            log("   ⚠️ Gemini 调用失败，改用本地规则：%s" % str(e)[:160])
    if not lead.get("drafts") and lead["grade"] not in ("D", "E") and lead["score"] >= min_score:
        lead["drafts"], lead["whatsapp_msg"] = D.template_drafts(lead, cfg)
    if not lead.get("market"):
        lead["market"] = market_of(lead.get("country", ""), lead.get("market", ""))
    if lead.get("drafts") and lead.get("status") in (None, "", "new"):
        lead["status"] = "drafted"
    elif not lead.get("status"):
        lead["status"] = "new"
    return lead


# ===========================================================================
# 4. 导入：OKKI / 海关 CSV / XLSX / 手工网址
# ===========================================================================
COLMAP = {
    "company": ("company", "company name", "公司", "公司名称", "公司名", "客户名称", "客户", "importer", "buyer", "进口商", "采购商", "empresa", "razón social"),
    "country": ("country", "国家", "国家/地区", "地区", "país", "pais"),
    "website": ("website", "web", "url", "网址", "官网", "公司网址", "domain", "域名", "sitio web"),
    "email": ("email", "e-mail", "邮箱", "邮件", "电子邮箱", "联系邮箱", "correo"),
    "contact": ("contact", "contact name", "联系人", "姓名", "name", "contacto"),
    "phone": ("phone", "tel", "telephone", "电话", "手机", "mobile", "whatsapp", "teléfono"),
    "note": ("note", "notes", "description", "products", "product", "备注", "产品", "产品描述", "主营产品", "业务简介", "采购产品", "hs描述", "货物描述"),
}


def _match_col(header):
    h = (header or "").strip().lower()
    for key, names in COLMAP.items():
        if h in names:
            return key
    for key, names in COLMAP.items():
        if any(n in h for n in names if len(n) > 2):
            return key
    return None


def read_xlsx(path_or_bytes):
    """纯标准库读取 xlsx 第一个工作表 → 二维列表。"""
    zf = zipfile.ZipFile(io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else path_or_bytes)
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    shared = []
    if "xl/sharedStrings.xml" in zf.namelist():
        for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    sheets = sorted(n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", n))
    root = ET.fromstring(zf.read(sheets[0]))
    rows = []
    for row in root.iter("{%s}row" % ns["m"]):
        cells = {}
        for c in row.findall("m:c", ns):
            ref = re.match(r"([A-Z]+)", c.get("r", "A")).group(1)
            col = 0
            for ch in ref:
                col = col * 26 + ord(ch) - 64
            v = c.find("m:v", ns)
            t = c.get("t")
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
            else:
                val = v.text if v is not None else ""
            cells[col - 1] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


def rows_from_file(filename, content):
    if filename.lower().endswith((".xlsx", ".xlsm")):
        return read_xlsx(content)
    text = content.decode("utf-8-sig", errors="replace") if isinstance(content, bytes) else content
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(io.StringIO(text), dialect))


def records_from_rows(rows):
    # 找到表头行（前 10 行中匹配列最多的一行）
    best, best_i = {}, 0
    for i, r in enumerate(rows[:10]):
        m = {}
        for j, h in enumerate(r):
            k = _match_col(str(h))
            if k and k not in m:
                m[k] = j
        if len(m) > len(best):
            best, best_i = m, i
    if "company" not in best and "website" not in best and "email" not in best:
        raise ValueError("无法识别表头：需要至少包含 公司名称/网址/邮箱 之一")
    recs = []
    for r in rows[best_i + 1:]:
        g = lambda k: (str(r[best[k]]).strip() if k in best and best[k] < len(r) and r[best[k]] is not None else "")
        rec = {k: g(k) for k in COLMAP}
        if rec["company"] or rec["website"] or rec["email"]:
            recs.append(rec)
    return recs


def make_lead(domain, **kw):
    return {
        "id": "L%d%04d" % (int(time.time() * 1000), random.randint(0, 9999)),
        "domain": domain, "company": kw.get("company", ""), "country": kw.get("country", ""),
        "market": kw.get("market", ""), "website": kw.get("website", ""), "emails": kw.get("emails", []),
        "phones": kw.get("phones", []), "whatsapp": kw.get("whatsapp", ""), "contact": kw.get("contact", ""),
        "source": kw.get("source", ""), "query": kw.get("query", ""), "snippet": kw.get("snippet", ""),
        "note": kw.get("note", ""), "status": "new", "grade": "", "score": 0, "touches": [],
        "created": today_str(), "updated": now_str(), "enriched": False,
    }


def add_records(recs, source, log=print):
    """把导入记录合并进线索库（按域名/公司名去重），返回新增数量。"""
    with _lock:
        leads = load_leads()
        idx_dom = {l["domain"]: l for l in leads if l.get("domain")}
        idx_name = {l.get("company", "").strip().lower(): l for l in leads if l.get("company")}
        added = 0
        for rec in recs:
            dom = norm_domain(rec.get("website") or "") or (norm_domain(rec["email"]) if rec.get("email") else "")
            if dom in ("gmail.com", "hotmail.com", "yahoo.com", "outlook.com", "163.com", "qq.com", "live.com"):
                dom_key = ""
            else:
                dom_key = dom
            exist = idx_dom.get(dom_key) if dom_key else idx_name.get(rec.get("company", "").strip().lower())
            emails = [e.strip().lower() for e in re.split(r"[;,\s]+", rec.get("email", "")) if "@" in e]
            if exist:
                exist["emails"] = list(dict.fromkeys((exist.get("emails") or []) + emails))[:5]
                for k in ("country", "contact", "note"):
                    if rec.get(k) and not exist.get(k):
                        exist[k] = rec[k]
                continue
            country = rec.get("country", "") or guess_country(dom_key)
            ld = make_lead(dom_key or ("noweb-%d" % random.randint(10 ** 6, 10 ** 7)), company=rec.get("company", ""),
                           country=country, market=market_of(country), website=rec.get("website", ""), emails=emails,
                           phones=[re.sub(r"\D", "", rec["phone"])] if rec.get("phone") else [],
                           contact=rec.get("contact", ""), source=source, note=rec.get("note", ""))
            if not dom_key:
                ld["enriched"] = True  # 无官网，直接用导入信息评分
            leads.append(ld)
            if dom_key:
                idx_dom[dom_key] = ld
            idx_name[ld["company"].strip().lower()] = ld
            added += 1
        save_leads(leads)
    log("📥 导入 [%s]：%d 条记录，新增 %d 条（其余为重复已合并）" % (source, len(recs), added))
    return added


def import_file(filename, content, log=print):
    recs = records_from_rows(rows_from_file(filename, content))
    return add_records(recs, "导入:" + os.path.basename(filename), log)


def import_urls(urls, log=print, source="手工网址"):
    recs = []
    cfg = load_config()
    for u in urls:
        u = u.strip()
        if not u or u.startswith("#"):
            continue
        if is_blacklisted(norm_domain(u), cfg):
            log("⏭️ 跳过平台/黑名单网址：%s" % u)
            continue
        recs.append({"website": u if "://" in u else "https://" + u, "company": "", "country": "", "email": "",
                     "contact": "", "phone": "", "note": ""})
    return add_records(recs, source, log) if recs else 0


def scan_inbox(log):
    """自动导入 data/inbox/ 下的 CSV/XLSX 与 data/urls.txt。"""
    total = 0
    for fn in sorted(os.listdir(INBOX_DIR)):
        p = os.path.join(INBOX_DIR, fn)
        if not os.path.isfile(p) or not fn.lower().endswith((".csv", ".xlsx", ".xlsm", ".txt", ".tsv")):
            continue
        try:
            with open(p, "rb") as f:
                content = f.read()
            if fn.lower().endswith(".txt") and b"," not in content[:2000] and b"\t" not in content[:2000]:
                total += import_urls(content.decode("utf-8", "replace").splitlines(), log, "导入:" + fn)
            else:
                total += import_file(fn, content, log)
            shutil.move(p, os.path.join(INBOX_DONE_DIR, "%s_%s" % (today_str(), fn)))
        except Exception as e:
            log("⚠️ 导入 %s 失败：%s" % (fn, e))
    if os.path.exists(URLS_PATH):
        with open(URLS_PATH, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        if any(l.strip() and not l.startswith("#") for l in lines):
            total += import_urls(lines, log)
            with open(URLS_PATH, "w", encoding="utf-8") as f:
                f.write("# 每行一个客户官网，下次运行自动抓取并评分（处理后自动清空）\n")
    return total


# ===========================================================================
# 5. 主流程
# ===========================================================================
def run_pipeline(log, do_search=True, use_ai=True, max_new=None):
    cfg = load_config()
    state = load_state()
    started = now_str()
    stats = {"searched": 0, "found": 0, "new": 0, "enriched": 0, "with_email": 0, "qualified": 0, "drafted": 0,
             "filtered": 0, "imported": 0}
    log("🚀 自动获客流水线启动  (搜索=%s, AI=%s)" % ("开" if do_search else "关",
                                             "开" if (use_ai and cfg['api'].get('gemini_key')) else "关(本地规则)"))

    # Step 1: 导入收件箱
    stats["imported"] = scan_inbox(log)

    # Step 2: 搜索发现
    if do_search:
        queries = pick_queries(cfg, state)
        with _lock:
            known = {l["domain"] for l in load_leads()}
        new_recs = []
        for q in queries:
            try:
                results = search(q, cfg, log)
            except Exception as e:
                log("⚠️ 搜索失败 [%s]：%s" % (q["q"], str(e)[:160]))
                continue
            if results is None:
                break
            stats["searched"] += 1
            fresh = 0
            for r in results:
                dom = norm_domain(r.get("url", ""))
                stats["found"] += 1
                if not dom or dom in known or is_blacklisted(dom, cfg):
                    continue
                known.add(dom)
                country = guess_country(dom, q.get("gl"))
                new_recs.append(make_lead(dom, website=r["url"], company="", country=country,
                                          market=q.get("market") or market_of(country), source="Google搜索",
                                          query=q["q"], snippet=(r.get("title", "") + " — " + r.get("snippet", ""))[:400],
                                          phones=[re.sub(r"\D", "", r["phone"])] if r.get("phone") else []))
                fresh += 1
            log("🔎 [%s/%s] \"%s\" → %d 条结果，%d 个新域名" % (q.get("market"), q.get("gl"), q["q"], len(results), fresh))
            time.sleep(0.6)
        if new_recs:
            with _lock:
                leads = load_leads()
                leads.extend(new_recs)
                save_leads(leads)
        stats["new"] = len(new_recs)
        save_state(state)

    # Step 3: 8 路并发抓官网 + 评分 + 写草稿（处理所有未富化线索）
    limit = int(max_new or cfg["limits"].get("max_new_leads_per_run", 40))
    with _lock:
        pending = [l for l in load_leads() if not l.get("qualified_at")]
    pending = pending[:limit]
    log("🧠 待背调评分线索：%d 条（8 线程并发加速）" % len(pending))

    if pending:
        stats_lock = threading.Lock()
        updated_map = {}

        def _flush_updates():
            with _lock:
                with stats_lock:
                    if not updated_map:
                        return
                    snapshot = dict(updated_map)
                    updated_map.clear()
                leads = load_leads()
                for j, x in enumerate(leads):
                    if x.get("id") in snapshot:
                        leads[j] = snapshot[x["id"]]
                save_leads(leads)

        def _process_one(idx, ld):
            res_stat = {"enriched": 0, "with_email": 0, "filtered": 0, "qualified": 0, "drafted": 0}
            try:
                if not ld.get("enriched"):
                    enrich(ld, cfg, log)
                    ld["enriched"] = True
                    res_stat["enriched"] = 1
                qualify(ld, cfg, log, use_ai=use_ai)
                ld["qualified_at"] = now_str()
                ld["page_text"] = (ld.get("page_text") or "")[:1200]
                if ld.get("emails"):
                    res_stat["with_email"] = 1
                if ld["grade"] in ("D", "E"):
                    res_stat["filtered"] = 1
                else:
                    res_stat["qualified"] = 1
                if ld.get("drafts"):
                    res_stat["drafted"] = 1
                log("  %2d. [%s|%3d分] %s (%s) %s %s" % (
                    idx, ld["grade"], ld["score"], ld.get("company") or ld["domain"],
                    ld.get("country") or "?", "📧" + ld["emails"][0] if ld.get("emails") else "无邮箱",
                    "✍️已写草稿" if ld.get("drafts") else ""))
            except Exception as e:
                ld["qualified_at"] = now_str()
                ld["fetch_error"] = str(e)[:160]
                log("  %2d. ⚠️ %s 处理失败：%s" % (idx, ld.get("domain"), str(e)[:120]))
            need_flush = False
            with stats_lock:
                for k, v in res_stat.items():
                    stats[k] += v
                updated_map[ld["id"]] = ld
                if len(updated_map) >= 5:
                    need_flush = True
            if need_flush:
                _flush_updates()

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(_process_one, i, ld) for i, ld in enumerate(pending, 1)]
            concurrent.futures.wait(futs)
        _flush_updates()

    # Step 4: 生成每日报告
    from report import write_daily_report
    path = write_daily_report(load_config())
    log("📋 今日待发清单已生成：%s" % path)
    state = load_state()
    state.setdefault("runs", []).append({"started": started, "finished": now_str(), **stats})
    state["runs"] = state["runs"][-60:]
    state["last_run"] = now_str()
    save_state(state)
    log("✅ 完成：搜索 %(searched)d 次 / 新域名 %(new)d / 抓取 %(enriched)d / 有邮箱 %(with_email)d / "
        "合格 %(qualified)d / 草稿 %(drafted)d / 拦截 D·E %(filtered)d / 导入 %(imported)d" % stats)
    return stats
