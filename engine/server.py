# -*- coding: utf-8 -*-
"""ANJIA 工作台本地服务（仅监听 127.0.0.1）
  python3 engine/server.py        → 打开 http://127.0.0.1:8765
提供：工作台页面 + 线索库 API + 一键运行获客流水线 + 实时日志 + 配置读写 + 名单导入
"""
import base64
import json
import os
import sys
import threading
import traceback
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import (OUTPUT_DIR, ROOT, STEP_LABEL, RunLogger, daily_queue, load_config, load_leads, load_state,  # noqa
                  next_followup, now_str, save_config, save_leads, today_str, update_lead, _lock)
import pipeline  # noqa: E402
import mailer  # noqa: E402
from report import write_daily_report  # noqa: E402
import updater  # noqa: E402

PORT = int(os.environ.get("ANJIA_PORT", "8765"))
WORKBENCH = os.path.join(ROOT, "workbench.html")
ALLOWED_ORIGINS = {"null", "http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT}

RUN = {"running": False, "logger": None, "last_stats": None, "error": None}
SECRET_KEYS = ("serper_key", "gemini_key", "google_cse_key")


def mask(v):
    return (v[:4] + "…" + v[-4:]) if v and len(v) > 10 else ("已设置" if v else "")


def public_config():
    cfg = load_config()
    out = json.loads(json.dumps(cfg))
    for k in SECRET_KEYS:
        out["api"][k + "_set"] = bool(cfg["api"].get(k))
        out["api"][k] = mask(cfg["api"].get(k, ""))
    mail = out.setdefault("mail", {})
    raw_pwd = cfg.get("mail", {}).get("password", "")
    mail["password_set"] = bool(raw_pwd)
    mail["password"] = mask(raw_pwd)
    return out


def start_run(opts):
    if RUN["running"]:
        return False

    def work():
        log = RunLogger("run")
        RUN.update(running=True, logger=log, error=None)
        try:
            RUN["last_stats"] = pipeline.run_pipeline(log, do_search=opts.get("search", True), use_ai=opts.get("ai", True),
                                                      max_new=opts.get("max"))
        except Exception as e:
            RUN["error"] = str(e)
            log("❌ 运行出错：%s" % e)
            log(traceback.format_exc()[-800:])
        finally:
            RUN["running"] = False
            log.close()

    threading.Thread(target=work, daemon=True).start()
    return True


def lead_view(ld):
    """返回给前端的精简线索（不含长网页文本）。"""
    v = {k: ld.get(k) for k in ("id", "domain", "company", "country", "market", "website", "emails", "phones", "whatsapp",
                                "contact", "source", "query", "grade", "score", "reason", "status", "touches", "created",
                                "buyer_type", "products_interest", "drafts", "whatsapp_msg", "ai", "lang", "description",
                                "note", "fetch_error", "qualified_at", "synced", "replies")}
    step, due = next_followup(ld)
    v["next_step"] = step
    v["next_due"] = due.isoformat() if due else None
    return v


def schedule_restart():
    def _do():
        try:
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except Exception:
            pass
    threading.Timer(0.6, _do).start()


class H(BaseHTTPRequestHandler):
    server_version = "AnjiaWorkbench/1.0"

    def log_message(self, fmt, *args):
        pass

    def _cors(self):
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _send(self, code, body, ctype="application/json; charset=utf-8", cache_control="no-store"):
        data = body if isinstance(body, bytes) else (json.dumps(body, ensure_ascii=False).encode("utf-8")
                                                     if not isinstance(body, str) else body.encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 30 * 1024 * 1024:
            raise ValueError("文件过大")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def _origin_ok(self):
        o = self.headers.get("Origin")
        return o is None or o in ALLOWED_ORIGINS

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        p = urlparse(self.path).path
        try:
            if p in ("/", "/index.html", "/workbench.html"):
                with open(WORKBENCH, "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if p.startswith("/output/"):
                fp = os.path.realpath(os.path.join(OUTPUT_DIR, os.path.basename(p)))
                if fp.startswith(os.path.realpath(OUTPUT_DIR)) and os.path.isfile(fp):
                    with open(fp, "rb") as f:
                        return self._send(200, f.read(), "text/html; charset=utf-8")
                return self._send(404, {"error": "not found"})
            if p.startswith("/assets/"):
                rel = p[len("/assets/"):].lstrip("/")
                if not rel or ".." in rel.split("/") or "\\" in rel:
                    return self._send(403, {"error": "forbidden asset path"})
                assets_root = os.path.realpath(os.path.join(ROOT, "assets"))
                fp = os.path.realpath(os.path.join(assets_root, rel))
                if fp.startswith(assets_root + os.sep) and os.path.isfile(fp):
                    low = fp.lower()
                    if low.endswith((".jpg", ".jpeg")):
                        ctype = "image/jpeg"
                        cc = "public, max-age=86400"
                    elif low.endswith(".png"):
                        ctype = "image/png"
                        cc = "public, max-age=86400"
                    elif low.endswith(".webp"):
                        ctype = "image/webp"
                        cc = "public, max-age=86400"
                    elif low.endswith(".json"):
                        ctype = "application/json; charset=utf-8"
                        cc = "no-store"
                    else:
                        return self._send(403, {"error": "unsupported asset type"})
                    with open(fp, "rb") as f:
                        return self._send(200, f.read(), ctype, cache_control=cc)
                return self._send(404, {"error": "asset not found"})
            if not self._origin_ok():
                return self._send(403, {"error": "forbidden origin"})
            if p == "/api/status":
                st = load_state()
                cfg = load_config()
                leads = load_leads()
                fu, fresh = daily_queue(leads, cfg)
                return self._send(200, {
                    "ok": True, "running": RUN["running"], "last_run": st.get("last_run"), "runs": st.get("runs", [])[-10:],
                    "error": RUN["error"], "today": today_str(),
                    "keys": {"search": bool(cfg["api"].get("serper_key") or (cfg["api"].get("google_cse_key") and cfg["api"].get("google_cse_cx"))),
                             "gemini": bool(cfg["api"].get("gemini_key")),
                             "mail": mailer.is_mail_configured(cfg)},
                    "mail_configured": mailer.is_mail_configured(cfg),
                    "sent_today": mailer.sent_today_count(leads),
                    "daily_limit": int((cfg.get("mail") or {}).get("daily_limit") or 35),
                    "batch_running": mailer.batch_status().get("running", False),
                    "queue": {"followups": len(fu), "fresh": len(fresh)}, "total": len(leads)})
            if p == "/api/mail/status":
                cfg = load_config()
                leads = load_leads()
                m = cfg.get("mail") or {}
                return self._send(200, {
                    "ok": True,
                    "configured": mailer.is_mail_configured(cfg),
                    "smtp_host": m.get("smtp_host", ""),
                    "imap_host": m.get("imap_host", ""),
                    "username": m.get("username", ""),
                    "sent_today": mailer.sent_today_count(leads),
                    "daily_limit": int(m.get("daily_limit") or 35),
                    "presets": mailer.MAIL_PRESETS,
                    "batch": mailer.batch_status(),
                })
            if p == "/api/leads":
                return self._send(200, [lead_view(l) for l in load_leads()])
            if p == "/api/queue":
                cfg = load_config()
                fu, fresh = daily_queue(load_leads(), cfg)
                return self._send(200, {
                    "followups": [dict(lead_view(l), step=s, due=d.isoformat()) for l, s, d in fu],
                    "fresh": [dict(lead_view(l), step="d0", due=today_str()) for l in fresh]})
            if p == "/api/log":
                lg = RUN["logger"]
                return self._send(200, {"running": RUN["running"], "lines": lg.lines[-300:] if lg else []})
            if p == "/api/config":
                return self._send(200, public_config())
            if p == "/api/catalog":
                return self._send(200, {"ok": True, "items": mailer.load_catalog()})
            if p == "/api/update/info":
                return self._send(200, updater.local_info())
            if p == "/api/update/check":
                return self._send(200, updater.check_update())
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        p = urlparse(self.path).path
        if not self._origin_ok():
            return self._send(403, {"error": "forbidden origin"})
        try:
            body = self._body()
            if p == "/api/run":
                ok = start_run(body)
                return self._send(200 if ok else 409, {"ok": ok, "msg": "已启动" if ok else "已有任务在运行"})
            if p == "/api/lead":
                lid, action = body.get("id"), body.get("action")
                with _lock:
                    leads = load_leads()
                    ld = next((x for x in leads if x.get("id") == lid), None)
                    if not ld:
                        return self._send(404, {"error": "lead not found"})
                    if action == "sent":
                        step = body.get("step") or next_followup(ld)[0] or "d0"
                        ld.setdefault("touches", [])
                        if not any(t.get("step") == step for t in ld["touches"]):
                            ld["touches"].append({"step": step, "date": today_str(), "channel": body.get("channel", "email")})
                        ld["status"] = "sent"
                        if step == "d14":
                            ld["status"] = "done"
                    elif action == "skip_step":
                        step = body.get("step") or next_followup(ld)[0]
                        if step:
                            ld.setdefault("touches", []).append({"step": step, "date": today_str(), "channel": "skipped"})
                    elif action == "replied":
                        ld["status"] = "replied"
                        if ld.get("grade") in ("S", "C", ""):
                            ld["grade"] = "A"
                    elif action == "reject":
                        ld["status"] = "rejected"
                        ld["grade"] = body.get("grade", "D")
                    elif action == "bounced":
                        ld["status"] = "bounced"
                        if ld.get("emails"):
                            ld.setdefault("bad_emails", []).append(ld["emails"].pop(0))
                            if ld["emails"]:
                                ld["status"] = "drafted"
                    elif action == "update":
                        for k in ("grade", "company", "country", "contact", "note", "status", "whatsapp", "market"):
                            if k in body:
                                ld[k] = body[k]
                        if "emails" in body:
                            ld["emails"] = [e.strip().lower() for e in body["emails"] if "@" in e]
                        if "drafts" in body and isinstance(body["drafts"], dict):
                            ld.setdefault("drafts", {}).update(body["drafts"])
                    elif action == "synced":
                        ld["synced"] = True
                    elif action == "requalify":
                        ld.pop("qualified_at", None)
                        ld.pop("drafts", None)
                    elif action == "delete":
                        leads.remove(ld)
                        save_leads(leads)
                        return self._send(200, {"ok": True})
                    ld["updated"] = now_str()
                    save_leads(leads)
                    return self._send(200, lead_view(ld))
            if p == "/api/import":
                if body.get("urls"):
                    n = pipeline.import_urls(body["urls"])
                elif body.get("filename") and body.get("content_b64"):
                    n = pipeline.import_file(body["filename"], base64.b64decode(body["content_b64"]))
                elif body.get("records"):
                    n = pipeline.add_records(body["records"], body.get("source", "工作台"))
                else:
                    return self._send(400, {"error": "缺少 urls / 文件 / records"})
                return self._send(200, {"ok": True, "added": n})
            if p == "/api/config":
                cfg = load_config()
                for k, v in (body.get("api") or {}).items():
                    if k in SECRET_KEYS and (not v or "…" in str(v) or v == "已设置"):
                        if v == "":
                            continue
                        continue  # 掩码值不覆盖
                    cfg["api"][k] = v
                for k in (body.get("clear_keys") or []):
                    if k in SECRET_KEYS:
                        cfg["api"][k] = ""
                    elif k == "mail_password":
                        cfg.setdefault("mail", {})["password"] = ""
                for sec in ("company", "limits", "markets", "schedule"):
                    if isinstance(body.get(sec), dict):
                        cfg[sec].update(body[sec])
                if isinstance(body.get("mail"), dict):
                    mail_in = dict(body["mail"])
                    mpwd = mail_in.pop("password", None)
                    cfg.setdefault("mail", {}).update(mail_in)
                    if mpwd and "…" not in str(mpwd) and mpwd != "已设置":
                        cfg["mail"]["password"] = mpwd
                if isinstance(body.get("queries"), list):
                    cfg["queries"] = [q for q in body["queries"] if q.get("q")]
                if isinstance(body.get("blacklist_domains"), list):
                    cfg["blacklist_domains"] = body["blacklist_domains"]
                save_config(cfg)
                return self._send(200, public_config())
            if p == "/api/mail/test":
                cfg = load_config()
                return self._send(200, mailer.test_smtp(cfg, body.get("to")))
            if p == "/api/mail/send":
                cfg = load_config()
                ld = mailer.send_lead_step(
                    body.get("id"),
                    body.get("step") or "d0",
                    cfg,
                    override_to=body.get("to"),
                    override_subject=body.get("subject"),
                    override_body=body.get("body"),
                    attachments=body.get("attachments"),
                )
                return self._send(200, {"ok": True, "lead": lead_view(ld)})
            if p == "/api/mail/batch/start":
                cfg = load_config()
                items = body.get("items")
                if not items:
                    fu, fresh = daily_queue(load_leads(), cfg)
                    items = [
                        {"id": l["id"], "step": s, "company": l.get("company") or l.get("domain"), "to": (l.get("emails") or [""])[0]}
                        for l, s, _ in fu if (l.get("emails") or [])
                    ] + [
                        {"id": l["id"], "step": "d0", "company": l.get("company") or l.get("domain"), "to": (l.get("emails") or [""])[0]}
                        for l in fresh if (l.get("emails") or [])
                    ]
                auto_attach = body.get("auto_attach", "none")
                return self._send(200, {"ok": True, "batch": mailer.start_batch(items, cfg, auto_attach=auto_attach)})
            if p == "/api/mail/batch/stop":
                return self._send(200, {"ok": True, "batch": mailer.stop_batch()})
            if p == "/api/mail/scan":
                cfg = load_config()
                res = mailer.scan_inbox_replies(cfg, days=body.get("days", 7), limit=body.get("limit", 60))
                return self._send(200, res)
            if p == "/api/report":
                path = write_daily_report(load_config())
                return self._send(200, {"ok": True, "url": "/output/" + os.path.basename(path)})
            if p == "/api/update/repo":
                return self._send(200, updater.set_repo(body.get("repo", ""), body.get("branch", "main")))
            if p == "/api/update/apply":
                res = updater.apply_update(body.get("repo") or None)
                if res.get("restart_needed"):
                    schedule_restart()
                return self._send(200, res)
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)})


def main():
    load_config()  # 首次运行生成 config.json
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = "http://127.0.0.1:%d" % PORT
    print("✅ ANJIA 外贸工作台已启动：%s   (Ctrl+C 退出)" % url)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
