# -*- coding: utf-8 -*-
"""ANJIA 工作台在线热更新模块（纯 Python 标准库，接收端无需安装 Git）
从绑定的 GitHub 仓库拉取最新程序文件（workbench.html / engine/*.py / 启动脚本 / 文档），
严格保护本机 config.json 与 data/leads.json 等业务数据不被覆盖。
"""
import io
import json
import os
import re
import ssl
import time
import urllib.request
import zipfile

from core import ROOT, load_config, save_config

VERSION_PATH = os.path.join(ROOT, "version.json")
UA = "AnjiaWorkbenchUpdater/1.2"
_SSL = ssl.create_default_context()

PROTECTED_EXACT = {
    "config.json",
    "data/leads.json",
    "data/state.json",
    "data/urls.txt",
}
PROTECTED_PREFIXES = (
    ".git/",
    "logs/",
    "output/",
    "data/inbox/",
)
ALLOWED_EXACT = {
    "workbench.html",
    "version.json",
    "README.md",
    "部署到他人电脑完整指南.md",
    "data/客户导入模板.csv",
}


def parse_repo(raw):
    """支持 'owner/repo' 或 'https://github.com/owner/repo(.git)'。"""
    s = (raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"^https?://github\.com/", "", s, flags=re.I)
    s = re.sub(r"\.git/?$", "", s, flags=re.I).strip("/")
    parts = s.split("/")
    if len(parts) >= 2 and re.match(r"^[A-Za-z0-9_.-]+$", parts[0]) and re.match(r"^[A-Za-z0-9_.-]+$", parts[1]):
        return "%s/%s" % (parts[0], parts[1])
    raise ValueError("GitHub 仓库格式不正确，请填 用户名/仓库名 或 https://github.com/用户名/仓库名")


def local_info():
    info = {"version": "1.0.0", "updated": "", "repo": "", "branch": "main", "notes": ""}
    if os.path.exists(VERSION_PATH):
        try:
            with open(VERSION_PATH, "r", encoding="utf-8") as f:
                info.update(json.load(f))
        except Exception:
            pass
    cfg = load_config()
    if cfg.get("update_repo"):
        info["repo"] = cfg["update_repo"]
    if cfg.get("update_branch"):
        info["branch"] = cfg["update_branch"]
    return info


def set_repo(raw_repo, branch="main"):
    repo = parse_repo(raw_repo) if raw_repo else ""
    branch = (branch or "main").strip() or "main"
    cfg = load_config()
    cfg["update_repo"] = repo
    cfg["update_branch"] = branch
    save_config(cfg)
    # 同步写入本机 version.json，方便打包分发时自带仓库地址
    if os.path.exists(VERSION_PATH):
        try:
            with open(VERSION_PATH, "r", encoding="utf-8") as f:
                v = json.load(f)
            v["repo"] = repo
            v["branch"] = branch
            with open(VERSION_PATH, "w", encoding="utf-8") as f:
                json.dump(v, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
    return {"repo": repo, "branch": branch}


def _fetch_bytes(urls, timeout=15):
    last_err = None
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
                return r.read()
        except Exception as e:
            last_err = e
    raise RuntimeError("连接更新源失败：%s" % last_err)


def _ver_tuple(v):
    nums = [int(x) for x in re.findall(r"\d+", str(v or "0"))]
    return tuple(nums or [0])


def check_update(override_repo=None):
    loc = local_info()
    repo = parse_repo(override_repo) if override_repo else parse_repo(loc.get("repo", ""))
    branch = loc.get("branch") or "main"
    if not repo:
        return {"configured": False, "local": loc, "has_update": False, "msg": "尚未绑定 GitHub 更新仓库"}
    ts = int(time.time())
    raw_urls = [
        "https://raw.githubusercontent.com/%s/%s/version.json?t=%d" % (repo, branch, ts),
        "https://ghfast.top/https://raw.githubusercontent.com/%s/%s/version.json?t=%d" % (repo, branch, ts),
    ]
    data = _fetch_bytes(raw_urls, timeout=12)
    rem = json.loads(data.decode("utf-8"))
    has_upd = (_ver_tuple(rem.get("version")) > _ver_tuple(loc.get("version"))) or (
        rem.get("version") and rem.get("version") != loc.get("version") and rem.get("updated", "") >= loc.get("updated", "")
    )
    return {
        "configured": True,
        "repo": repo,
        "branch": branch,
        "local": loc,
        "remote": rem,
        "has_update": bool(has_upd),
    }


def _is_safe_updatable(rel):
    rel = rel.replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        return False
    if rel in PROTECTED_EXACT or any(rel.startswith(p) for p in PROTECTED_PREFIXES):
        return False
    if rel in ALLOWED_EXACT:
        return True
    if "/" not in rel and rel.endswith((".command", ".bat", ".md")):
        return True
    if rel.startswith("engine/") and rel.endswith(".py") and rel.count("/") == 1:
        return True
    if rel.startswith("assets/") and rel.count("/") <= 2 and rel.endswith((".json", ".jpg", ".jpeg", ".png", ".webp")):
        return True
    return False


def apply_update(override_repo=None):
    loc = local_info()
    old_ver = loc.get("version", "1.0.0")
    repo = parse_repo(override_repo) if override_repo else parse_repo(loc.get("repo", ""))
    branch = loc.get("branch") or "main"
    if not repo:
        raise ValueError("尚未配置 GitHub 更新仓库地址")
    ts = int(time.time())
    zip_urls = [
        "https://codeload.github.com/%s/zip/refs/heads/%s?t=%d" % (repo, branch, ts),
        "https://ghfast.top/https://github.com/%s/archive/refs/heads/%s.zip?t=%d" % (repo, branch, ts),
    ]
    raw = _fetch_bytes(zip_urls, timeout=35)
    zf = zipfile.ZipFile(io.BytesIO(raw))
    updated_files = []
    engine_touched = False
    for member in zf.infolist():
        if member.is_dir():
            continue
        # GitHub zip 顶层带有一层 repo-branch/ 目录前缀
        parts = member.filename.replace("\\", "/").split("/", 1)
        if len(parts) < 2:
            continue
        rel = parts[1]
        if not _is_safe_updatable(rel):
            continue
        dest = os.path.realpath(os.path.join(ROOT, rel))
        if not dest.startswith(os.path.realpath(ROOT) + os.sep):
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        content = zf.read(member)
        tmp = dest + ".upd"
        with open(tmp, "wb") as f:
            f.write(content)
        os.replace(tmp, dest)
        if dest.endswith(".command"):
            try:
                os.chmod(dest, 0o755)
            except OSError:
                pass
        if rel.startswith("engine/"):
            engine_touched = True
        updated_files.append(rel)

    if not updated_files:
        raise RuntimeError("更新包中未找到有效的工作台文件，请确认仓库目录结构正确")

    # 确保本机 config.json 记录该 repo
    cfg = load_config()
    cfg["update_repo"] = repo
    cfg["update_branch"] = branch
    save_config(cfg)

    new_loc = local_info()
    return {
        "ok": True,
        "repo": repo,
        "old_version": old_ver,
        "new_version": new_loc.get("version", old_ver),
        "notes": new_loc.get("notes", ""),
        "updated_count": len(updated_files),
        "updated_files": updated_files,
        "restart_needed": engine_touched,
    }
