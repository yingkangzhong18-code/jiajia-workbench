#!/bin/zsh
cd "$(dirname "$0")" || exit 1
PORT="${ANJIA_PORT:-8765}"
if lsof -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1; then
  echo "🟢 工作台本地引擎已在运行，正在打开浏览器 http://127.0.0.1:$PORT ..."
  open "http://127.0.0.1:$PORT"
  exit 0
fi
echo "🚀 正在启动安加外贸全能工作台 Pro（本地获客引擎端口 $PORT）..."
echo "   保持本窗口开启即可使用自动获客功能；按 Ctrl+C 可随时退出。"
exec /usr/bin/python3 engine/server.py
