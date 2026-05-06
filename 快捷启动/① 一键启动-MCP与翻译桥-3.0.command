#!/bin/bash
# 双击在终端中一键启动：MCP WebSocket (9509) + 翻译桥 (8787)
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"
exec "$ROOT/scripts/start-mcp-and-translate.sh" foreground
