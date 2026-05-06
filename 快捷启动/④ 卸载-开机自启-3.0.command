#!/bin/bash
# 双击卸载：移除登录自启（不再自动拉起服务，已运行的进程需自行结束）
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_3="$(cd "$DIR/.." && pwd)"
bash "$ROOT_3/ops/uninstall-launchd.sh"
echo ""
read -r -p "按回车关闭窗口…"
