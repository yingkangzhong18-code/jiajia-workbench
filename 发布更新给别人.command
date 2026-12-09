#!/bin/zsh
cd "$(dirname "$0")" || exit 1

echo "=========================================="
echo "  🚀 发布工作台更新到 GitHub（别人一键同步）"
echo "=========================================="

# 1. 安全自检：绝不允许密钥或客户数据进入 Git 暂存区
TRACKED_SECRETS=$(git ls-files config.json data/leads.json data/state.json logs output 2>/dev/null)
if [ -n "$TRACKED_SECRETS" ]; then
  echo "❌ 发现敏感文件被 Git 跟踪：$TRACKED_SECRETS"
  echo "   已中止发布，请先执行 git rm --cached 移除后再试！"
  read -k 1
  exit 1
fi

# 2. 检查远程仓库 origin 是否已绑定
ORIGIN=$(git remote get-url origin 2>/dev/null)
if [ -z "$ORIGIN" ]; then
  echo "⚠️ 尚未绑定 GitHub 远程仓库。"
  echo "请先在浏览器打开 https://github.com/new 创建一个仓库（例如 anjia-workbench，选 Public），"
  echo -n "然后把仓库链接粘贴到这里（例如 https://github.com/你的用户名/anjia-workbench.git）: "
  read REPO_URL
  REPO_URL=$(echo "$REPO_URL" | xargs)
  if [ -z "$REPO_URL" ]; then
    echo "已取消。"
    exit 1
  fi
  git remote add origin "$REPO_URL"
  ORIGIN="$REPO_URL"
fi

# 3. 同步 repo 到 version.json & config.json，并自动递增版本号
echo -n "请输入本次更新说明（直接回车使用默认说明）: "
read NOTE

/usr/bin/python3 - "$ORIGIN" "$NOTE" <<'PY'
import datetime, json, os, re, sys
sys.path.insert(0, os.path.join(os.getcwd(), "engine"))
import updater

origin, note = sys.argv[1], sys.argv[2].strip()
repo = updater.parse_repo(origin)
vpath = os.path.join(os.getcwd(), "version.json")
with open(vpath, "r", encoding="utf-8") as f:
    v = json.load(f)
parts = [int(x) for x in re.findall(r"\d+", str(v.get("version", "1.2.0")))]
while len(parts) < 3:
    parts.append(0)
parts[2] += 1
new_ver = ".".join(str(x) for x in parts[:3])
v["version"] = new_ver
v["updated"] = datetime.date.today().isoformat()
v["repo"] = repo
v["branch"] = "main"
if note:
    v["notes"] = note
with open(vpath, "w", encoding="utf-8") as f:
    json.dump(v, f, ensure_ascii=False, indent=2)
updater.set_repo(repo, "main")
print(f"✅ 版本号已更新为 v{new_ver}（仓库：{repo}）")
PY

NEW_VER=$(/usr/bin/python3 -c 'import json; print(json.load(open("version.json"))["version"])')

# 4. 提交并推送到 GitHub
git add -A
if git diff --cached --quiet; then
  echo "ℹ️ 没有检测到新的文件改动，直接尝试推送现有提交..."
else
  git commit -m "release v${NEW_VER}: ${NOTE:-update workbench}" || exit 1
fi

echo "📤 正在推送到 $ORIGIN ..."
git push -u origin main
if [ $? -eq 0 ]; then
  echo ""
  echo "🎉 发布成功！别人现在打开工作台点顶部「🔄 更新」→「⚡ 一键热更新到最新版」即可同步到 v${NEW_VER}！"
else
  echo ""
  echo "❌ 推送失败：请检查网络连接或 GitHub 登录凭据（可在终端使用 Personal Access Token 登录一次）。"
fi

echo "\n按任意键关闭窗口..."
read -k 1
