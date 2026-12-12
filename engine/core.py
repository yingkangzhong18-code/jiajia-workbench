# -*- coding: utf-8 -*-
"""ANJIA 自动获客引擎 - 公共模块：路径 / 配置 / 线索数据库 / 日志 / 工具函数
仅依赖 Python 3.8+ 标准库，无需 pip 安装任何包。
"""
import json
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE_DIR = os.path.join(ROOT, "engine")
DATA_DIR = os.path.join(ROOT, "data")
INBOX_DIR = os.path.join(DATA_DIR, "inbox")
INBOX_DONE_DIR = os.path.join(INBOX_DIR, "_imported")
OUTPUT_DIR = os.path.join(ROOT, "output")
LOG_DIR = os.path.join(ROOT, "logs")
CONFIG_PATH = os.path.join(ROOT, "config.json")
DB_PATH = os.path.join(DATA_DIR, "leads.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
URLS_PATH = os.path.join(DATA_DIR, "urls.txt")

for _d in (DATA_DIR, INBOX_DIR, INBOX_DONE_DIR, OUTPUT_DIR, LOG_DIR):
    os.makedirs(_d, exist_ok=True)

_lock = threading.RLock()

# 跟进节奏：首封(d0) → 第3天 → 第7天 → 第14天
FOLLOWUP_STEPS = [("d0", 0), ("d3", 3), ("d7", 7), ("d14", 14)]
STEP_LABEL = {"d0": "首封开发信", "d3": "第3天追问规格", "d7": "第7天价值跟进", "d14": "第14天最后一封"}

# ---------------------------------------------------------------------------
# 默认配置（首次运行自动生成 config.json，之后在工作台或文件里修改）
# ---------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "company": {
        "brand": "ANJIA GROUP",
        "legal_name": "HEBEI CONQUER HARDWARE WIRE MESH CO.,LTD",
        "founded": 1996,
        "factory": "72,000㎡ factory in Anping, Hebei",
        "certs": "TÜV Rheinland audited, ISO9001/14001, CE, RoHS",
        "usp": "up to 10 SKUs mixed in one container, OEM packing, CAD drawing support",
        "websites": "www.aj.market | www.anjiahardware.com",
        "sender_name": "Lydia",
        "sender_email": "fence@yasw.com",
        "whatsapp": "8613678992064",
    },
    "api": {
        "search_provider": "serper",          # serper | google_cse
        "serper_key": "",
        "google_cse_key": "",
        "google_cse_cx": "",
        "gemini_key": "",
        "gemini_model": "gemini-3.8-flash",
        "gemini_base": "https://generativelanguage.googleapis.com",
    },
    "limits": {
        "queries_per_run": 8,            # 每次运行消耗的搜索次数（Serper 免费 2500 次）
        "results_per_query": 10,
        "max_new_leads_per_run": 40,     # 每次最多抓取多少个新官网
        "fetch_timeout": 12,
        "daily_send_cap": 30,            # 每日待发首封上限（防止邮箱被封）
        "min_score_to_draft": 55,        # 低于此分数不生成草稿
    },
    "schedule": {"hour": 8, "minute": 30},
    "mail": {
        "provider": "custom",
        "smtp_host": "",
        "smtp_port": 465,
        "smtp_ssl": True,
        "imap_host": "",
        "imap_port": 993,
        "imap_ssl": True,
        "username": "",
        "password": "",
        "from_name": "Lydia | ANJIA GROUP",
        "reply_to": "",
        "min_delay_sec": 20,
        "max_delay_sec": 45,
        "daily_limit": 35,
    },
    "markets": {
        "south_america": {"enabled": True, "label": "南美 · 矿业基建"},
        "middle_east": {"enabled": True, "label": "中东 · 安防工程"},
        "sea": {"enabled": True, "label": "东南亚 · 五金批发"},
        "europe": {"enabled": True, "label": "欧洲 · CE 护栏"},
        "north_america_au": {"enabled": True, "label": "北美/澳洲 · 围栏农牧"},
    },
    # 搜索词库：q=搜索词, gl=国家代码, hl=语言, market=市场
    "queries": [
        # 南美（西语/葡语买家词，避开 manufacturer/supplier 以减少同行）
        {"q": "importador malla electrosoldada gaviones", "gl": "cl", "hl": "es", "market": "south_america"},
        {"q": "distribuidor alambre de púas concertina", "gl": "pe", "hl": "es", "market": "south_america"},
        {"q": "ferretería mayorista mallas y alambres", "gl": "co", "hl": "es", "market": "south_america"},
        {"q": "gaviones distribuidor obras mineras", "gl": "pe", "hl": "es", "market": "south_america"},
        {"q": "importadora de alambrados y cercos", "gl": "ar", "hl": "es", "market": "south_america"},
        {"q": "distribuidora tela soldada arame farpado atacado", "gl": "br", "hl": "pt", "market": "south_america"},
        {"q": "importador malla ciclónica alambre galvanizado", "gl": "ec", "hl": "es", "market": "south_america"},
        {"q": "distribuidor concertina seguridad perimetral", "gl": "mx", "hl": "es", "market": "south_america"},
        # 中东
        {"q": "perimeter security fencing contractor", "gl": "ae", "hl": "en", "market": "middle_east"},
        {"q": "358 anti climb fence installation company", "gl": "sa", "hl": "en", "market": "middle_east"},
        {"q": "razor wire fencing trading LLC", "gl": "ae", "hl": "en", "market": "middle_east"},
        {"q": "fencing contracting company Qatar", "gl": "qa", "hl": "en", "market": "middle_east"},
        {"q": "building materials trading wire mesh Oman", "gl": "om", "hl": "en", "market": "middle_east"},
        # 东南亚
        {"q": "hardware wholesaler wire mesh distributor", "gl": "ph", "hl": "en", "market": "sea"},
        {"q": "distributor kawat harmonika kawat duri", "gl": "id", "hl": "id", "market": "sea"},
        {"q": "hexagonal wire netting wholesaler Malaysia", "gl": "my", "hl": "en", "market": "sea"},
        {"q": "nhà phân phối lưới thép hàn", "gl": "vn", "hl": "vi", "market": "sea"},
        {"q": "construction hardware wholesale nails wire Thailand", "gl": "th", "hl": "en", "market": "sea"},
        # 欧洲
        {"q": "Zaun Großhandel Doppelstabmatten Gabionen", "gl": "de", "hl": "de", "market": "europe"},
        {"q": "fencing wholesale distributor mesh panels", "gl": "uk", "hl": "en", "market": "europe"},
        {"q": "négoce clôture grillage panneaux rigides", "gl": "fr", "hl": "fr", "market": "europe"},
        {"q": "hekwerk groothandel gaas", "gl": "nl", "hl": "nl", "market": "europe"},
        {"q": "ogrodzenia hurtownia panele siatka", "gl": "pl", "hl": "pl", "market": "europe"},
        {"q": "distributore recinzioni rete elettrosaldata", "gl": "it", "hl": "it", "market": "europe"},
        # 北美 / 澳洲
        {"q": "fence supply wholesale distributor", "gl": "us", "hl": "en", "market": "north_america_au"},
        {"q": "farm fencing wire distributor", "gl": "ca", "hl": "en", "market": "north_america_au"},
        {"q": "rural supplies wholesale fencing wire", "gl": "au", "hl": "en", "market": "north_america_au"},
        {"q": "fencing materials wholesaler", "gl": "nz", "hl": "en", "market": "north_america_au"},
    ],
    # 搜索结果中直接跳过的平台/目录/同行站点
    "blacklist_domains": [
        "alibaba.com", "aliexpress.com", "made-in-china.com", "globalsources.com", "indiamart.com",
        "tradeindia.com", "dhgate.com", "amazon.", "ebay.", "mercadolibre.", "mercadolivre.", "facebook.com",
        "instagram.com", "linkedin.com", "youtube.com", "wikipedia.org", "pinterest.", "twitter.com", "x.com",
        "tiktok.com", "reddit.com", "quora.com", "yelp.", "yellowpages", "paginasamarillas", "kompass.com",
        "europages.", "ec21.com", "tradekey.com", "go4worldbusiness.com", "homedepot.com", "lowes.com",
        "bunnings.com.au", "walmart.", "temu.com", "shopee.", "lazada.", "tokopedia.", "bukalapak.",
        "google.", "gov", "wordpress.com", "blogspot.", "medium.com",
    ],
}


def deep_merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    with _lock:
        if not os.path.exists(CONFIG_PATH):
            save_config(DEFAULT_CONFIG)
            return json.loads(json.dumps(DEFAULT_CONFIG))
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user = json.load(f)
        cfg = deep_merge(DEFAULT_CONFIG, user)
        # 环境变量优先（适合不想把 Key 写入文件的场景）
        for env, key in (("SERPER_API_KEY", "serper_key"), ("GEMINI_API_KEY", "gemini_key"),
                         ("GOOGLE_CSE_KEY", "google_cse_key"), ("GOOGLE_CSE_CX", "google_cse_cx")):
            if os.environ.get(env):
                cfg["api"][key] = os.environ[env]
        return cfg


def save_config(cfg):
    with _lock:
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_PATH)
        try:
            os.chmod(CONFIG_PATH, 0o600)  # 含 API Key，仅本人可读
        except OSError:
            pass


# ---------------------------------------------------------------------------
# JSON 文件数据库
# ---------------------------------------------------------------------------
def _read_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return fallback


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_leads():
    with _lock:
        return _read_json(DB_PATH, [])


def save_leads(leads):
    with _lock:
        _write_json(DB_PATH, leads)


def load_state():
    with _lock:
        return _read_json(STATE_PATH, {"query_cursor": 0, "runs": []})


def save_state(state):
    with _lock:
        _write_json(STATE_PATH, state)


def update_lead(lead_id, patch):
    """线程安全地更新单条线索，返回更新后的线索。"""
    with _lock:
        leads = load_leads()
        for ld in leads:
            if ld.get("id") == lead_id:
                ld.update(patch)
                ld["updated"] = now_str()
                save_leads(leads)
                return ld
    return None


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def today_str():
    return date.today().isoformat()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_date(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def norm_domain(url_or_domain):
    s = (url_or_domain or "").strip().lower()
    if not s:
        return ""
    if "@" in s and "/" not in s:
        s = s.split("@", 1)[1]
    if not re.match(r"^[a-z]+://", s):
        s = "http://" + s
    host = urlparse(s).netloc.split(":")[0]
    return host[4:] if host.startswith("www.") else host


def is_blacklisted(domain, cfg):
    d = domain.lower()
    for b in cfg.get("blacklist_domains", []):
        b = b.lower()
        if b == "gov":
            if re.search(r"\.gov(\.[a-z]{2})?$|\.gob\.|\.gov\.", d):
                return True
        elif b.endswith("."):
            if b in d + ".":
                return True
        elif d == b or d.endswith("." + b) or (("." not in b) and b in d):
            return True
    return False


COUNTRY_BY_TLD = {
    "cl": "Chile", "pe": "Peru", "co": "Colombia", "br": "Brazil", "ar": "Argentina", "ec": "Ecuador",
    "mx": "Mexico", "bo": "Bolivia", "uy": "Uruguay", "py": "Paraguay", "ve": "Venezuela", "pa": "Panama",
    "cr": "Costa Rica", "gt": "Guatemala", "do": "Dominican Rep.",
    "ae": "UAE", "sa": "Saudi Arabia", "qa": "Qatar", "om": "Oman", "kw": "Kuwait", "bh": "Bahrain",
    "jo": "Jordan", "eg": "Egypt", "iq": "Iraq", "tr": "Turkey", "il": "Israel",
    "ph": "Philippines", "id": "Indonesia", "my": "Malaysia", "vn": "Vietnam", "th": "Thailand",
    "sg": "Singapore", "kh": "Cambodia", "mm": "Myanmar", "lk": "Sri Lanka", "bd": "Bangladesh", "pk": "Pakistan",
    "de": "Germany", "uk": "UK", "fr": "France", "nl": "Netherlands", "pl": "Poland", "it": "Italy",
    "es": "Spain", "pt": "Portugal", "be": "Belgium", "at": "Austria", "ch": "Switzerland", "se": "Sweden",
    "dk": "Denmark", "no": "Norway", "fi": "Finland", "ie": "Ireland", "cz": "Czechia", "ro": "Romania",
    "gr": "Greece", "hu": "Hungary",
    "us": "USA", "ca": "Canada", "au": "Australia", "nz": "New Zealand", "za": "South Africa",
    "ng": "Nigeria", "ke": "Kenya", "gh": "Ghana", "tz": "Tanzania",
}

MARKET_BY_COUNTRY = {}
for _c in ["Chile", "Peru", "Colombia", "Brazil", "Argentina", "Ecuador", "Mexico", "Bolivia", "Uruguay",
           "Paraguay", "Venezuela", "Panama", "Costa Rica", "Guatemala", "Dominican Rep."]:
    MARKET_BY_COUNTRY[_c] = "south_america"
for _c in ["UAE", "Saudi Arabia", "Qatar", "Oman", "Kuwait", "Bahrain", "Jordan", "Egypt", "Iraq", "Turkey", "Israel"]:
    MARKET_BY_COUNTRY[_c] = "middle_east"
for _c in ["Philippines", "Indonesia", "Malaysia", "Vietnam", "Thailand", "Singapore", "Cambodia", "Myanmar",
           "Sri Lanka", "Bangladesh", "Pakistan"]:
    MARKET_BY_COUNTRY[_c] = "sea"
for _c in ["Germany", "UK", "France", "Netherlands", "Poland", "Italy", "Spain", "Portugal", "Belgium", "Austria",
           "Switzerland", "Sweden", "Denmark", "Norway", "Finland", "Ireland", "Czechia", "Romania", "Greece", "Hungary"]:
    MARKET_BY_COUNTRY[_c] = "europe"
for _c in ["USA", "Canada", "Australia", "New Zealand"]:
    MARKET_BY_COUNTRY[_c] = "north_america_au"

GL_TO_COUNTRY = dict(COUNTRY_BY_TLD)
GL_TO_COUNTRY["gb"] = "UK"


def guess_country(domain, gl=""):
    tld = domain.rsplit(".", 1)[-1] if "." in domain else ""
    if tld in COUNTRY_BY_TLD:
        return COUNTRY_BY_TLD[tld]
    return GL_TO_COUNTRY.get((gl or "").lower(), "")


def market_of(country, fallback=""):
    return MARKET_BY_COUNTRY.get(country, fallback or "")


class RunLogger:
    """同时写入文件和内存（供工作台实时查看运行日志）。"""

    def __init__(self, name="run"):
        self._lock = threading.Lock()
        self.lines = []
        self.path = os.path.join(LOG_DIR, "%s_%s.log" % (name, datetime.now().strftime("%Y%m%d_%H%M%S")))
        self._f = open(self.path, "a", encoding="utf-8")

    def __call__(self, msg):
        line = "[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg)
        with self._lock:
            self.lines.append(line)
            if len(self.lines) > 800:
                self.lines = self.lines[-800:]
            try:
                print(line, flush=True)
            except Exception:
                pass
            self._f.write(line + "\n")
            self._f.flush()

    def close(self):
        with self._lock:
            try:
                self._f.close()
            except Exception:
                pass


def next_followup(lead):
    """根据已发送记录计算下一步跟进：返回 (step, due_date) 或 (None, None)。"""
    if lead.get("status") in ("replied", "rejected", "bounced", "done"):
        return None, None
    touches = {t.get("step") for t in lead.get("touches", [])}
    first = None
    for t in lead.get("touches", []):
        if t.get("step") == "d0":
            first = parse_date(t.get("date"))
    if not first:
        return ("d0", date.today()) if lead.get("drafts") else (None, None)
    for step, offset in FOLLOWUP_STEPS[1:]:
        if step not in touches:
            return step, first + timedelta(days=offset)
    return None, None


def daily_queue(leads, cfg):
    """生成今日待办：到期跟进 + 新首封（按分数排序，受每日上限约束）。"""
    today = date.today()
    followups, fresh = [], []
    for ld in leads:
        if ld.get("grade") in ("D", "E"):
            continue
        step, due = next_followup(ld)
        if not step:
            continue
        if step == "d0":
            if ld.get("status") in ("drafted", "new") and ld.get("drafts", {}).get("d0"):
                fresh.append(ld)
        elif due and due <= today:
            followups.append((ld, step, due))
    fresh.sort(key=lambda x: -(x.get("score") or 0))
    cap = int(cfg["limits"].get("daily_send_cap", 30))
    sent_today = sum(1 for ld in leads for t in ld.get("touches", [])
                     if t.get("step") == "d0" and t.get("date") == today.isoformat())
    fresh = fresh[: max(0, cap - sent_today)]
    followups.sort(key=lambda x: x[2])
    return followups, fresh
