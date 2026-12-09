#!/bin/zsh
cd "$(dirname "$0")" || exit 1
echo "=========================================="
echo "  ⏰ ANJIA 每日自动获客定时任务管理 (launchd)"
echo "=========================================="
/usr/bin/python3 engine/schedule_ctl.py status
echo ""
echo "请选择操作："
echo "  1) 开启/更新每日定时获客（默认每天 08:30）"
echo "  2) 自定义每日运行时间（如 09:00）"
echo "  3) 关闭并卸载定时任务"
echo "  q) 退出"
echo -n "输入选项 [1/2/3/q]: "
read choice
case "$choice" in
  1) /usr/bin/python3 engine/schedule_ctl.py install 08:30 ;;
  2)
    echo -n "请输入每日运行时间 (24小时制 HH:MM，例如 09:00): "
    read hm
    /usr/bin/python3 engine/schedule_ctl.py install "$hm"
    ;;
  3) /usr/bin/python3 engine/schedule_ctl.py uninstall ;;
  *) echo "已退出" ;;
esac
echo "\n按任意键关闭窗口..."
read -k 1
