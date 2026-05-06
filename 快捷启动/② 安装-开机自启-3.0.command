#!/bin/bash
# 双击安装：用户登录后自动启动 MCP(9509) + 翻译桥(8787)。需已配置 3.0/backend/.env
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_3="$(cd "$DIR/.." && pwd)"
echo "正在安装开机自启（LaunchAgent）…"
echo ""
if ! bash "$ROOT_3/ops/install-launchd.sh"; then
  echo ""
  read -r -p "安装未成功，按回车关闭窗口…"
  exit 1
fi
echo ""
read -r -p "完成。按回车关闭窗口…"
