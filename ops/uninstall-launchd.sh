#!/usr/bin/env bash
#
# 移除用户级 LaunchAgent，不再登录自启。
#
set -euo pipefail

PLIST_NAME="com.mastergo.translate3.services.plist"
PLIST_DST="$HOME/Library/LaunchAgents/$PLIST_NAME"

if [[ -f "$PLIST_DST" ]]; then
  launchctl bootout "gui/$(id -u)/$PLIST_NAME" 2>/dev/null || \
    launchctl unload "$PLIST_DST" 2>/dev/null || true
  rm -f "$PLIST_DST"
  echo "已移除: $PLIST_DST"
else
  echo "未找到已安装的 plist: $PLIST_DST"
fi

echo "说明：已运行的 python/bun 进程不会自动结束，请自行结束或注销后不再自动拉起。"
