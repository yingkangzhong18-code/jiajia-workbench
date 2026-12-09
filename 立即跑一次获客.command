#!/bin/zsh
cd "$(dirname "$0")" || exit 1
echo "🚀 开始执行一轮自动获客（导入 data/inbox → 搜索 → 抓官网邮箱 → 评分 → 生成开发信草稿）..."
/usr/bin/python3 engine/acquire.py run
if [ -f "output/latest.html" ]; then
  echo "📋 正在打开今日待发清单 output/latest.html ..."
  open "output/latest.html"
fi
echo "\n按任意键关闭窗口..."
read -k 1
