# -*- coding: utf-8 -*-
"""ANJIA 自动获客引擎 · 命令行入口

  python3 engine/acquire.py run               # 完整流程：导入收件箱 → 搜索 → 抓官网 → 评分 → 草稿 → 日报
  python3 engine/acquire.py run --no-search   # 只处理已导入的名单/网址（不消耗搜索额度）
  python3 engine/acquire.py run --no-ai       # 不调用 Gemini，仅本地规则评分 + 模板草稿
  python3 engine/acquire.py import 名单.xlsx   # 导入 OKKI/海关 Excel 或 CSV
  python3 engine/acquire.py urls a.com b.com  # 加入手工网址
  python3 engine/acquire.py report            # 只重新生成今日待发清单
  python3 engine/acquire.py stats             # 查看线索池统计
"""
import argparse
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import RunLogger, load_config, load_leads  # noqa: E402
import pipeline  # noqa: E402
from report import write_daily_report  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="ANJIA 自动获客引擎")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run")
    r.add_argument("--no-search", action="store_true")
    r.add_argument("--no-ai", action="store_true")
    r.add_argument("--max", type=int, default=None, help="本次最多背调多少条")
    i = sub.add_parser("import")
    i.add_argument("files", nargs="+")
    u = sub.add_parser("urls")
    u.add_argument("urls", nargs="+")
    sub.add_parser("report")
    sub.add_parser("stats")
    a = ap.parse_args()

    if a.cmd == "run":
        log = RunLogger("run")
        try:
            pipeline.run_pipeline(log, do_search=not a.no_search, use_ai=not a.no_ai, max_new=a.max)
        finally:
            log.close()
    elif a.cmd == "import":
        for f in a.files:
            with open(f, "rb") as fh:
                pipeline.import_file(f, fh.read())
        print("下一步：python3 engine/acquire.py run --no-search")
    elif a.cmd == "urls":
        pipeline.import_urls(a.urls)
    elif a.cmd == "report":
        print(write_daily_report(load_config()))
    elif a.cmd == "stats":
        leads = load_leads()
        print("线索总数:", len(leads))
        print("分级:", dict(Counter(l.get("grade") or "未评" for l in leads)))
        print("状态:", dict(Counter(l.get("status") for l in leads)))
        print("市场:", dict(Counter(l.get("market") or "?" for l in leads)))
        print("有邮箱:", sum(1 for l in leads if l.get("emails")))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
