# -*- coding: utf-8 -*-
"""ANJIA 外贸邮箱直发、防封号安全控频群发 & IMAP 回盘/退信自动扫描模块（纯 Python 标准库）"""
import email
import email.header
import email.utils
from email.message import EmailMessage
import imaplib
import json
import mimetypes
import os
import random
import re
import smtplib
import ssl
import threading
import time
from datetime import date, timedelta

from core import ROOT, RunLogger, _lock, load_config, load_leads, norm_domain, now_str, save_leads, today_str

_SSL = ssl.create_default_context()
ASSETS_DIR = os.path.join(ROOT, "assets")
PRODUCTS_DIR = os.path.join(ASSETS_DIR, "products")
CATALOG_PATH = os.path.join(ASSETS_DIR, "catalog.json")

MAIL_PRESETS = {
    "qq_exmail": {
        "label": "腾讯企业邮",
        "smtp_host": "smtp.exmail.qq.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "imap_host": "imap.exmail.qq.com",
        "imap_port": 993,
        "imap_ssl": True,
    },
    "aliyun": {
        "label": "阿里企业邮",
        "smtp_host": "smtp.mxhichina.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "imap_host": "imap.mxhichina.com",
        "imap_port": 993,
        "imap_ssl": True,
    },
    "netease": {
        "label": "网易企业邮",
        "smtp_host": "smtp.qiye.163.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "imap_host": "imap.qiye.163.com",
        "imap_port": 993,
        "imap_ssl": True,
    },
    "gmail": {
        "label": "Gmail (需应用专用密码)",
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "imap_host": "imap.gmail.com",
        "imap_port": 993,
        "imap_ssl": True,
    },
    "outlook": {
        "label": "Outlook / Office 365",
        "smtp_host": "smtp.office365.com",
        "smtp_port": 587,
        "smtp_ssl": False,
        "imap_host": "outlook.office365.com",
        "imap_port": 993,
        "imap_ssl": True,
    },
    "qq": {
        "label": "个人 QQ 邮箱 (需授权码)",
        "smtp_host": "smtp.qq.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "imap_host": "imap.qq.com",
        "imap_port": 993,
        "imap_ssl": True,
    },
}

FREE_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com", "hotmail.com",
    "live.com", "msn.com", "qq.com", "163.com", "126.com", "sina.com", "icloud.com",
    "me.com", "aol.com", "proton.me", "protonmail.com", "mail.com", "yandex.com", "gmx.com",
}


def _mail_cfg(cfg):
    return (cfg or {}).get("mail") or {}


def load_catalog():
    if not os.path.isfile(CATALOG_PATH):
        return []
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def resolve_attachments(att_list, max_files=4, max_total_bytes=3_600_000):
    if not att_list:
        return []
    catalog = load_catalog()
    by_id = {it.get("id"): it for it in catalog if it.get("id")}
    by_img = {it.get("image"): it for it in catalog if it.get("image")}
    for it in catalog:
        for ex in it.get("extra_images") or []:
            by_img.setdefault(ex, it)

    prod_root = os.path.realpath(PRODUCTS_DIR)
    seen = set()
    resolved = []
    total_bytes = 0

    for raw in att_list:
        token = str(raw or "").strip()
        if not token or ".." in token or "/" in token or "\\" in token:
            continue
        item = by_id.get(token) or by_img.get(token)
        fname = item["image"] if (item and token in by_id) else (token if item else None)
        if not fname or ".." in fname or "/" in fname or "\\" in fname:
            continue
        real = os.path.realpath(os.path.join(prod_root, os.path.basename(fname)))
        if not real.startswith(prod_root + os.sep) or not os.path.isfile(real):
            continue
        if real in seen:
            continue
        sz = os.path.getsize(real)
        if total_bytes + sz > max_total_bytes:
            continue
        seen.add(real)
        total_bytes += sz
        clean_name = (item.get("attach_name") if (item and token in by_id) else os.path.basename(real)) or os.path.basename(real)
        mime, _ = mimetypes.guess_type(clean_name)
        maintype, subtype = (mime or "image/jpeg").split("/", 1)
        resolved.append((real, clean_name, maintype, subtype))
        if len(resolved) >= max_files:
            break
    return resolved


def auto_match_catalog(lead, limit=2):
    catalog = [it for it in load_catalog() if not it.get("is_cert")]
    if not catalog:
        return []
    ld = lead or {}
    parts = [
        " ".join(ld.get("products_interest") or []),
        ld.get("reason") or "",
        ld.get("description") or "",
        ld.get("query") or "",
        ((ld.get("drafts") or {}).get("d0") or {}).get("subject") or "",
        ((ld.get("drafts") or {}).get("d0") or {}).get("body") or "",
    ]
    hay = " ".join(parts).lower()
    scored = []
    for it in catalog:
        score = 0
        for kw in (it.get("keywords") or []):
            k = str(kw or "").lower().strip()
            if not k:
                continue
            if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", hay):
                score += 4 + len(k.split())
            elif k in hay:
                score += 2
        if (it.get("name_en") or "").lower() in hay or (it.get("name_cn") or "").lower() in hay:
            score += 5
        if score > 0:
            scored.append((score, it["id"]))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if scored:
        return [x[1] for x in scored[:limit]]

    market = (ld.get("market") or "").lower()
    if market == "middle_east":
        defaults = ["razor_wire", "358_security_fence"]
    elif market in ("south_america", "sea"):
        defaults = ["welded_wire_mesh", "gabions_mattress"]
    else:
        defaults = ["welded_3d_fence", "welded_wire_mesh"]
    return defaults[:limit]


def is_mail_configured(cfg):
    m = _mail_cfg(cfg)
    return bool((m.get("smtp_host") or "").strip() and (m.get("username") or "").strip() and (m.get("password") or ""))


def sent_today_count(leads):
    t_str = today_str()
    return sum(
        1
        for ld in leads
        for t in (ld.get("touches") or [])
        if t.get("date") == t_str and t.get("channel") != "skipped"
    )


def send_email(cfg, to_email, subject, body, attachments=None):
    m = _mail_cfg(cfg)
    host = (m.get("smtp_host") or "").strip()
    port = int(m.get("smtp_port") or 465)
    use_ssl = bool(m.get("smtp_ssl", port == 465))
    user = (m.get("username") or "").strip()
    pwd = m.get("password") or ""
    from_name = (m.get("from_name") or (cfg.get("company") or {}).get("sender_name") or "").strip()
    reply_to = (m.get("reply_to") or "").strip()
    to_addr = (to_email or "").strip()

    if not host or not user or not pwd:
        raise ValueError("尚未完整配置发信邮箱（SMTP 服务器 / 账号 / 授权码）")
    if not to_addr or "@" not in to_addr:
        raise ValueError("无效的收件人邮箱：%s" % to_addr)
    if not (subject or "").strip():
        raise ValueError("邮件标题不能为空")

    msg = EmailMessage()
    msg["From"] = email.utils.formataddr((from_name, user)) if from_name else user
    msg["To"] = to_addr
    msg["Subject"] = subject.strip()
    if reply_to and "@" in reply_to:
        msg["Reply-To"] = reply_to
    domain_part = user.split("@", 1)[1] if "@" in user else "anjia.local"
    msg_id = email.utils.make_msgid(domain=domain_part)
    msg["Message-ID"] = msg_id
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg.set_content(body or "", subtype="plain", charset="utf-8")

    resolved_atts = resolve_attachments(attachments)
    for real_path, clean_name, maintype, subtype in resolved_atts:
        with open(real_path, "rb") as af:
            msg.add_attachment(af.read(), maintype=maintype, subtype=subtype, filename=clean_name)

    if use_ssl or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20, context=_SSL) as server:
            server.login(user, pwd)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls(context=_SSL)
            server.ehlo()
            server.login(user, pwd)
            server.send_message(msg)

    return {"ok": True, "to": to_addr, "message_id": msg_id, "attachments": [x[1] for x in resolved_atts]}


def test_smtp(cfg, to_email=None):
    m = _mail_cfg(cfg)
    target = (to_email or m.get("username") or "").strip()
    return send_email(
        cfg,
        target,
        "佳佳百宝袋 · SMTP 直发通道验证成功",
        "您的工作台 SMTP 邮件直发配置验证通过，现在可启用单封直发与安全控频群发。",
    )


def send_lead_step(lead_id, step, cfg, override_to=None, override_subject=None, override_body=None, attachments=None):
    step = step or "d0"
    with _lock:
        leads = load_leads()
        ld = next((x for x in leads if x.get("id") == lead_id), None)
        if not ld:
            raise ValueError("未找到目标线索：%s" % lead_id)
        to_email = (override_to or ((ld.get("emails") or [None])[0]) or "").strip().lower()
        draft = (ld.get("drafts") or {}).get(step) or {}
        subject = (override_subject if override_subject is not None else draft.get("subject")) or ""
        body = (override_body if override_body is not None else draft.get("body")) or ""

    if not to_email or "@" not in to_email:
        raise ValueError("%s 暂无有效收件邮箱" % (ld.get("company") or ld.get("domain") or lead_id))
    if not subject.strip() or not body.strip():
        raise ValueError("%s 的 %s 草稿标题或正文为空" % (ld.get("company") or ld.get("domain") or lead_id, step))

    res = send_email(cfg, to_email, subject, body, attachments=attachments)

    with _lock:
        leads = load_leads()
        ld = next((x for x in leads if x.get("id") == lead_id), None)
        if ld:
            if override_to and "@" in to_email:
                emails = [to_email] + [e for e in (ld.get("emails") or []) if e != to_email]
                ld["emails"] = emails
            if override_subject is not None or override_body is not None:
                ld.setdefault("drafts", {})[step] = {"subject": subject.strip(), "body": body}
            ld.setdefault("touches", [])
            if not any(t.get("step") == step for t in ld["touches"]):
                ld["touches"].append({
                    "step": step,
                    "date": today_str(),
                    "channel": "smtp",
                    "to": to_email,
                    "message_id": res["message_id"],
                    "attachments": res.get("attachments") or [],
                })
            ld["status"] = "done" if step == "d14" else "sent"
            ld["updated"] = now_str()
            save_leads(leads)
        return ld


class _BatchSender:
    def __init__(self):
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._running = False
        self._total = 0
        self._done = 0
        self._sent = 0
        self._failed = 0
        self._current = ""
        self._logs = []

    def _log(self, text):
        line = "[%s] %s" % (now_str()[11:], text)
        with self._lock:
            self._logs.append(line)
            if len(self._logs) > 200:
                self._logs = self._logs[-200:]

    def status(self):
        with self._lock:
            return {
                "running": self._running,
                "total": self._total,
                "done": self._done,
                "sent": self._sent,
                "failed": self._failed,
                "current": self._current,
                "logs": list(self._logs[-40:]),
            }

    def stop(self):
        self._stop_event.set()
        self._log("收到停止指令，将在当前邮件完成后暂停…")
        return self.status()

    def start(self, items, cfg, auto_attach="none"):
        if not is_mail_configured(cfg):
            raise ValueError("请先在「引擎设置」中配置邮箱 SMTP 账号与授权码")
        auto_attach = auto_attach if auto_attach in ("none", "followup", "all") else "none"
        with _lock:
            leads = load_leads()
            already_today = sent_today_count(leads)
            lead_by_id = {x.get("id"): x for x in leads}
        m = _mail_cfg(cfg)
        daily_limit = max(1, int(m.get("daily_limit") or 35))
        remaining = max(0, daily_limit - already_today)
        if remaining <= 0:
            raise ValueError("今日已发送 %d 封，达到每日安全上限 %d 封" % (already_today, daily_limit))

        queue = list(items or [])[:remaining]
        if not queue:
            raise ValueError("待发队列为空或所有客户均无邮箱")

        with self._lock:
            if self._running:
                raise RuntimeError("批量发送任务已在运行中")
            self._stop_event.clear()
            self._running = True
            self._total = len(queue)
            self._done = 0
            self._sent = 0
            self._failed = 0
            self._current = ""
            self._logs = []

        min_d = max(5, int(m.get("min_delay_sec") or 20))
        max_d = max(min_d, int(m.get("max_delay_sec") or 45))
        logger = RunLogger("batch_mail")
        attach_label = {"none": "不自动附图", "followup": "跟进自动配1图", "all": "全部自动配1图"}[auto_attach]
        self._log("批量直发启动：计划 %d 封（%s · 今日已发 %d / 上限 %d，间隔 %d-%ds）" % (
            len(queue), attach_label, already_today, daily_limit, min_d, max_d
        ))
        logger("批量直发启动：%d 封（%s）" % (len(queue), attach_label))

        def _worker():
            try:
                for idx, item in enumerate(queue):
                    if self._stop_event.is_set():
                        self._log("已手动中止，剩余 %d 封未发送" % (len(queue) - idx))
                        break
                    lid = item.get("id")
                    step = item.get("step") or "d0"
                    label = item.get("company") or item.get("to") or lid
                    atts = item.get("attachments")
                    if atts is None and (auto_attach == "all" or (auto_attach == "followup" and step != "d0")):
                        atts = auto_match_catalog(lead_by_id.get(lid), limit=1)
                    with self._lock:
                        self._current = "%s (%s)" % (label, step)
                    try:
                        live_cfg = load_config()
                        ld = send_lead_step(lid, step, live_cfg, attachments=atts)
                        comp = (ld or {}).get("company") or (ld or {}).get("domain") or label
                        sent_atts = ((ld or {}).get("touches") or [{}])[-1].get("attachments") or []
                        att_info = (" · 附图:%s" % ",".join(sent_atts)) if sent_atts else ""
                        with self._lock:
                            self._sent += 1
                            self._done += 1
                        self._log("✓ [%d/%d] 已发送 %s (%s)%s" % (idx + 1, len(queue), comp, step, att_info))
                        logger("✓ 发送 %s (%s)%s" % (comp, step, att_info))
                    except Exception as e:
                        with self._lock:
                            self._failed += 1
                            self._done += 1
                        self._log("✕ [%d/%d] %s 失败：%s" % (idx + 1, len(queue), label, str(e)[:120]))
                        logger("✕ %s 失败：%s" % (label, str(e)[:120]))

                    if idx < len(queue) - 1 and not self._stop_event.is_set():
                        wait_sec = random.uniform(min_d, max_d)
                        end_t = time.monotonic() + wait_sec
                        while time.monotonic() < end_t:
                            if self._stop_event.is_set():
                                break
                            time.sleep(0.5)
                self._log("批量任务结束：成功 %d / 失败 %d" % (self._sent, self._failed))
            finally:
                with self._lock:
                    self._running = False
                    self._current = ""
                logger.close()

        threading.Thread(target=_worker, daemon=True).start()
        return self.status()


_BATCH = _BatchSender()


def batch_status():
    return _BATCH.status()


def start_batch(items, cfg, auto_attach="none"):
    return _BATCH.start(items, cfg, auto_attach=auto_attach)


def stop_batch():
    return _BATCH.stop()


def _decode_mime_header(raw_val):
    if not raw_val:
        return ""
    parts = []
    for chunk, enc in email.header.decode_header(str(raw_val)):
        if isinstance(chunk, bytes):
            for codec in (enc, "utf-8", "gb18030", "latin-1"):
                if not codec:
                    continue
                try:
                    parts.append(chunk.decode(codec, errors="strict"))
                    break
                except Exception:
                    continue
            else:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _decode_payload_bytes(payload, charset):
    if not payload:
        return ""
    for codec in (charset, "utf-8", "gb18030", "latin-1"):
        if not codec:
            continue
        try:
            return payload.decode(codec, errors="strict")
        except Exception:
            continue
    return payload.decode("utf-8", errors="replace")


def _extract_text_preview(msg, max_chars=600):
    plain_parts = []
    html_parts = []
    if msg.is_multipart():
        for part in msg.walk():
            cdisp = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in cdisp:
                continue
            ctype = (part.get_content_type() or "").lower()
            if ctype not in ("text/plain", "text/html"):
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            txt = _decode_payload_bytes(payload, part.get_content_charset())
            if ctype == "text/plain":
                plain_parts.append(txt)
            else:
                html_parts.append(txt)
    else:
        payload = msg.get_payload(decode=True)
        txt = _decode_payload_bytes(payload or b"", msg.get_content_charset())
        if (msg.get_content_type() or "").lower() == "text/html":
            html_parts.append(txt)
        else:
            plain_parts.append(txt)

    text = "\n".join(plain_parts).strip()
    if not text and html_parts:
        raw_html = "\n".join(html_parts)
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars]


def _extract_email_addrs(text):
    return [m.lower() for m in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text or "")]


def _is_bounce_message(from_addr, subject, snippet):
    low_from = (from_addr or "").lower()
    low_subj = (subject or "").lower()
    low_body = (snippet or "").lower()
    if "mailer-daemon" in low_from or "postmaster@" in low_from:
        return True
    bounce_markers = (
        "delivery status notification",
        "undelivered mail",
        "undeliverable",
        "mail delivery failed",
        "returned mail",
        "failure notice",
        "address not found",
        "550 5.1.1",
    )
    return any(m in low_subj or m in low_body[:240] for m in bounce_markers)


def _match_lead_indices(leads, from_email, own_email):
    """返回匹配到的线索下标列表：优先精确邮箱，其次非公共邮箱域名匹配。"""
    email_map = {}
    dom_map = {}
    for idx, ld in enumerate(leads):
        for e in (ld.get("emails") or []):
            email_map.setdefault(e.strip().lower(), []).append(idx)
        d = (ld.get("domain") or "").strip().lower()
        if d and d not in FREE_DOMAINS:
            dom_map.setdefault(d, []).append(idx)

    if from_email in email_map:
        return email_map[from_email]
    if "@" in from_email and from_email != own_email:
        sender_dom = norm_domain(from_email)
        if sender_dom and sender_dom not in FREE_DOMAINS and sender_dom in dom_map:
            return dom_map[sender_dom]
    return []


def scan_inbox_replies(cfg, days=7, limit=60):
    m = _mail_cfg(cfg)
    host = (m.get("imap_host") or "").strip()
    port = int(m.get("imap_port") or 993)
    use_ssl = bool(m.get("imap_ssl", port == 993))
    user = (m.get("username") or "").strip()
    pwd = m.get("password") or ""

    if not host or not user or not pwd:
        raise ValueError("尚未完整配置收件箱（IMAP 服务器 / 账号 / 授权码）")

    since_date = (date.today() - timedelta(days=max(1, int(days or 7)))).strftime("%d-%b-%Y")
    conn = None
    messages = []
    try:
        if use_ssl or port == 993:
            conn = imaplib.IMAP4_SSL(host, port, ssl_context=_SSL)
        else:
            conn = imaplib.IMAP4(host, port)
        conn.login(user, pwd)
        status, _ = conn.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("无法打开收件箱 INBOX")
        typ, data = conn.search(None, "(SINCE %s)" % since_date)
        if typ != "OK":
            raise RuntimeError("IMAP 搜索失败")
        ids = (data[0] or b"").split()
        target_ids = list(reversed(ids))[:max(1, int(limit or 60))]
        for mid in target_ids:
            ftyp, msg_data = conn.fetch(mid, "(RFC822)")
            if ftyp != "OK" or not msg_data:
                continue
            raw_bytes = None
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2:
                    raw_bytes = part[1]
                    break
            if not raw_bytes:
                continue
            msg = email.message_from_bytes(raw_bytes)
            from_raw = _decode_mime_header(msg.get("From", ""))
            _, from_addr = email.utils.parseaddr(from_raw)
            from_addr = (from_addr or "").strip().lower()
            subject = _decode_mime_header(msg.get("Subject", "")) or "(No Subject)"
            date_hdr = _decode_mime_header(msg.get("Date", ""))
            msg_id = (msg.get("Message-ID") or "").strip()
            snippet = _extract_text_preview(msg, max_chars=550)
            messages.append({
                "from": from_addr,
                "from_raw": from_raw,
                "subject": subject,
                "date": date_hdr,
                "message_id": msg_id,
                "snippet": snippet,
            })
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:
                pass

    own_email = user.lower()
    matched_replies = []
    bounces = []
    recent_messages = []

    with _lock:
        leads = load_leads()
        changed = False
        for item in messages:
            from_addr = item["from"]
            if not from_addr or from_addr == own_email:
                continue

            if _is_bounce_message(from_addr, item["subject"], item["snippet"]):
                cand_addrs = [a for a in _extract_email_addrs(item["subject"] + " " + item["snippet"]) if a != own_email]
                hit_bounce = False
                for bad in cand_addrs:
                    for idx in _match_lead_indices(leads, bad, own_email):
                        ld = leads[idx]
                        if bad in (ld.get("emails") or []):
                            ld["emails"].remove(bad)
                            ld.setdefault("bad_emails", [])
                            if bad not in ld["bad_emails"]:
                                ld["bad_emails"].append(bad)
                            ld["status"] = "drafted" if ld["emails"] else "bounced"
                            ld["updated"] = now_str()
                            changed = True
                            hit_bounce = True
                            bounces.append({
                                "id": ld.get("id"),
                                "company": ld.get("company") or ld.get("domain"),
                                "bounced_email": bad,
                                "subject": item["subject"],
                            })
                if not hit_bounce:
                    bounces.append({
                        "id": None,
                        "company": "未匹配退信",
                        "bounced_email": cand_addrs[0] if cand_addrs else from_addr,
                        "subject": item["subject"],
                    })
                continue

            indices = _match_lead_indices(leads, from_addr, own_email)
            if indices:
                for idx in indices:
                    ld = leads[idx]
                    replies_list = ld.setdefault("replies", [])
                    dedup_key = item["message_id"] or ("%s|%s" % (from_addr, item["subject"]))
                    exists = any((r.get("message_id") or ("%s|%s" % (r.get("from", ""), r.get("subject", "")))) == dedup_key for r in replies_list)
                    if not exists:
                        replies_list.insert(0, {
                            "date": item["date"] or today_str(),
                            "from": from_addr,
                            "subject": item["subject"],
                            "snippet": item["snippet"],
                            "message_id": dedup_key,
                        })
                        ld["status"] = "replied"
                        if ld.get("grade") in ("S", "C", ""):
                            ld["grade"] = "A"
                        ld["updated"] = now_str()
                        changed = True
                    matched_replies.append({
                        "id": ld.get("id"),
                        "company": ld.get("company") or ld.get("domain"),
                        "country": ld.get("country") or "",
                        "grade": ld.get("grade") or "A",
                        "from": from_addr,
                        "subject": item["subject"],
                        "date": item["date"],
                        "snippet": item["snippet"],
                    })

            if len(recent_messages) < 20:
                recent_messages.append({
                    "from": from_addr,
                    "from_raw": item["from_raw"],
                    "subject": item["subject"],
                    "date": item["date"],
                    "snippet": item["snippet"],
                    "matched": bool(indices),
                })

        if changed:
            save_leads(leads)

    return {
        "ok": True,
        "scanned": len(messages),
        "matched_replies": matched_replies,
        "bounces": bounces,
        "recent_messages": recent_messages,
    }
