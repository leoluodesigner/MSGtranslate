#!/usr/bin/env bash
#
# 安装用户级 LaunchAgent：登录后自动启动 MCP (9509) + 翻译桥 (8787)。
# 卸载请执行同目录 uninstall-launchd.sh
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_3="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG_DIR="${MASTERGO_TRANSLATE3_LOG_DIR:-$HOME/Library/Logs/mastergo-translate-3}"
mkdir -p "$LOG_DIR"

PLIST_NAME="com.mastergo.translate3.services.plist"
PLIST_SRC="$SCRIPT_DIR/$PLIST_NAME"
PLIST_DST="$HOME/Library/LaunchAgents/$PLIST_NAME"

if [[ ! -f "$ROOT_3/backend/.env" ]]; then
  echo "错误：缺少 $ROOT_3/backend/.env，请先配置火山密钥后再安装自启动。"
  exit 1
fi

if [[ ! -f "$PLIST_SRC" ]]; then
  echo "错误：找不到 $PLIST_SRC"
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents"

export INSTALL_ROOT_3="$ROOT_3"
export INSTALL_LOG_DIR="$LOG_DIR"
export PLIST_SRC="$PLIST_SRC"
export PLIST_DST="$PLIST_DST"
python3 <<'PY'
import os
from pathlib import Path

root = os.environ["INSTALL_ROOT_3"]
log = os.environ["INSTALL_LOG_DIR"]
src = Path(os.environ["PLIST_SRC"])
dst = Path(os.environ["PLIST_DST"])
text = src.read_text(encoding="utf-8")
text = text.replace("__ROOT_3__", root)
text = text.replace("__LOG_DIR__", log)
dst.write_text(text, encoding="utf-8")
PY

echo "已写入: $PLIST_DST"
echo "日志目录: $LOG_DIR"

# 先卸载旧作业（忽略错误）
launchctl bootout "gui/$(id -u)/$PLIST_NAME" 2>/dev/null || \
  launchctl unload "$PLIST_DST" 2>/dev/null || true

launchctl bootstrap "gui/$(id -u)" "$PLIST_DST"
launchctl enable "gui/$(id -u)/$PLIST_NAME" 2>/dev/null || true

echo ""
echo "已启用开机自启（用户登录后加载）。"
echo "查看包装脚本日志: tail -f \"$LOG_DIR/launchd-wrapper.log\""
echo "查看翻译桥日志: tail -f \"$LOG_DIR/translate-bridge.log\""
echo "查看 MCP 日志: tail -f \"$LOG_DIR/mcp-relay.log\" 或 mcp-bun.log"
