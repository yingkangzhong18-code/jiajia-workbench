# -*- coding: utf-8 -*-
"""macOS launchd 每日定时自动获客管理脚本（用户级 LaunchAgents，无需管理员密码）
用法：
  python3 engine/schedule_ctl.py install [HH:MM]   # 安装/更新每日定时任务（默认读取 config.json 的 08:30）
  python3 engine/schedule_ctl.py uninstall         # 卸载定时任务
  python3 engine/schedule_ctl.py status            # 查看当前状态
"""
import os
import plistlib
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import LOG_DIR, ROOT, load_config, save_config  # noqa: E402

LABEL = "com.anjia.workbench.acquire"
PLIST_PATH = os.path.expanduser("~/Library/LaunchAgents/%s.plist" % LABEL)
PYTHON_BIN = sys.executable or "/usr/bin/python3"
SCRIPT_PATH = os.path.join(ROOT, "engine", "acquire.py")


def build_plist(hour, minute):
    return {
        "Label": LABEL,
        "ProgramArguments": [PYTHON_BIN, SCRIPT_PATH, "run"],
        "WorkingDirectory": ROOT,
        "StartCalendarInterval": {"Hour": int(hour), "Minute": int(minute)},
        "StandardOutPath": os.path.join(LOG_DIR, "launchd_stdout.log"),
        "StandardErrorPath": os.path.join(LOG_DIR, "launchd_stderr.log"),
        "RunAtLoad": False,
        "EnvironmentVariables": {
            "PATH": "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin",
            "PYTHONIOENCODING": "utf-8",
        },
    }


def install(time_arg=None):
    cfg = load_config()
    if time_arg and ":" in time_arg:
        h, m = [int(x) for x in time_arg.split(":", 1)]
        cfg.setdefault("schedule", {})["hour"] = h
        cfg["schedule"]["minute"] = m
        save_config(cfg)
    else:
        h = int(cfg.get("schedule", {}).get("hour", 8))
        m = int(cfg.get("schedule", {}).get("minute", 30))

    os.makedirs(os.path.dirname(PLIST_PATH), exist_ok=True)
    if os.path.exists(PLIST_PATH):
        subprocess.run(["launchctl", "unload", PLIST_PATH], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(PLIST_PATH, "wb") as f:
        plistlib.dump(build_plist(h, m), f)
    res = subprocess.run(["launchctl", "load", PLIST_PATH], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "launchctl load 失败")
    print("✅ 已开启每日自动获客定时任务：每天 %02d:%02d 自动运行" % (h, m))
    print("   配置文件：%s" % PLIST_PATH)
    print("   生成清单：%s" % os.path.join(ROOT, "output", "latest.html"))


def uninstall():
    if os.path.exists(PLIST_PATH):
        subprocess.run(["launchctl", "unload", PLIST_PATH], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.remove(PLIST_PATH)
        print("🗑️ 已关闭并移除每日定时任务 (%s)" % LABEL)
    else:
        print("ℹ️ 当前未安装定时任务")


def status():
    if not os.path.exists(PLIST_PATH):
        print("⚪ 定时任务状态：未安装（可运行 `python3 engine/schedule_ctl.py install 08:30` 开启）")
        return
    with open(PLIST_PATH, "rb") as f:
        pl = plistlib.load(f)
    cal = pl.get("StartCalendarInterval", {})
    chk = subprocess.run(["launchctl", "list", LABEL], capture_output=True, text=True)
    loaded = (chk.returncode == 0)
    print("%s 定时任务状态：%s · 每天 %02d:%02d 自动执行" % (
        "🟢" if loaded else "🟡",
        "已加载生效" if loaded else "配置文件存在但未加载",
        cal.get("Hour", 8), cal.get("Minute", 30),
    ))
    print("   Plist: %s" % PLIST_PATH)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "install":
        install(sys.argv[2] if len(sys.argv) > 2 else None)
    elif cmd == "uninstall":
        uninstall()
    else:
        status()
