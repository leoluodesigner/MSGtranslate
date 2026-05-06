#!/usr/bin/env bash
#
# 同时启动 MCP WebSocket（默认 9509）与翻译桥（默认 8787）。
# 用法：
#   ./start-mcp-and-translate.sh foreground   # 终端一键：MCP 后台，翻译桥前台（Ctrl+C 会结束翻译并尝试结束 MCP）
#   ./start-mcp-and-translate.sh daemon       # 供 launchd 使用：两进程后台，日志写入 LOG_DIR
#

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_3="$(cd "$SCRIPT_DIR/.." && pwd)"
BACKEND="$ROOT_3/backend"
# 优先使用 backend/.venv，避免 macOS arm64 使用全局 pip 时混入 x86_64 扩展（如 pydantic_core）导致崩溃
if [[ -x "$BACKEND/.venv/bin/python3" ]]; then
  PYTHON="$BACKEND/.venv/bin/python3"
else
  PYTHON="python3"
fi
REPO_ROOT="$(cd "$ROOT_3/.." && pwd)"
SOCKET_DIR="$REPO_ROOT/talk-to-msg-main"
LOG_DIR="${MASTERGO_TRANSLATE3_LOG_DIR:-$HOME/Library/Logs/mastergo-translate-3}"

MGO_EXTRACT_CONCURRENCY="${MGO_EXTRACT_CONCURRENCY:-12}"
MGO_APPLY_CONCURRENCY="${MGO_APPLY_CONCURRENCY:-12}"
export MGO_EXTRACT_CONCURRENCY MGO_APPLY_CONCURRENCY

MODE="${1:-foreground}"

# shellcheck disable=SC2034
MCP_PID=""

# 检测本机 TCP 端口是否已有进程监听。
# @param $1 端口号
port_in_use() {
  local p="$1"
  lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1
}

require_backend() {
  if [[ ! -d "$BACKEND" ]]; then
    echo "错误：找不到 backend: $BACKEND" >&2
    exit 1
  fi
  if [[ ! -f "$BACKEND/.env" ]]; then
    echo "错误：请在 $BACKEND 配置 .env（火山密钥）。" >&2
    exit 1
  fi
}

ensure_python_deps_mcp() {
  cd "$BACKEND" || exit 1
  if ! "$PYTHON" -c "import websockets" 2>/dev/null; then
    echo "正在安装 websockets …"
    "$PYTHON" -m pip install -r requirements.txt
  fi
}

ensure_python_deps_translate() {
  cd "$BACKEND" || exit 1
  if ! "$PYTHON" -c "import dotenv, fastapi, uvicorn, pydantic, websockets; import volcenginesdktranslate20250301" 2>/dev/null; then
    echo "正在安装翻译桥依赖 …"
    "$PYTHON" -m pip install -r requirements.txt
  fi
}

# --- MCP ---

# 启动 MCP：优先 bun + talk-to-msg-main，否则 Python mcp_relay_ws.py。
# @param $1 日志模式：terminal（前台同机）| file（daemon 写日志）
start_mcp_impl() {
  local log_mode="$1"
  if port_in_use 9509; then
    echo "端口 9509 已在监听，跳过 MCP WebSocket。"
    return 1
  fi

  if [[ -d "$SOCKET_DIR" ]] && command -v bun >/dev/null 2>&1; then
    echo "使用 bun socket: $SOCKET_DIR"
    if [[ "$log_mode" == "file" ]]; then
      mkdir -p "$LOG_DIR"
      ( cd "$SOCKET_DIR" && exec bun run src/socket.ts ) >>"$LOG_DIR/mcp-bun.log" 2>&1 &
    else
      ( cd "$SOCKET_DIR" && exec bun run src/socket.ts ) &
    fi
    MCP_PID=$!
    echo "MCP 已启动 (PID $MCP_PID)。"
    return 0
  fi

  ensure_python_deps_mcp
  cd "$BACKEND" || exit 1
  if [[ "$log_mode" == "file" ]]; then
    mkdir -p "$LOG_DIR"
    "$PYTHON" mcp_relay_ws.py >>"$LOG_DIR/mcp-relay.log" 2>&1 &
  else
    "$PYTHON" mcp_relay_ws.py &
  fi
  MCP_PID=$!
  if [[ "$log_mode" == "file" ]]; then
    echo "MCP 已启动 (PID $MCP_PID)，日志: $LOG_DIR/mcp-relay.log"
  else
    echo "MCP 已启动 (PID $MCP_PID)。"
  fi
  return 0
}

# --- 翻译桥 ---

# 启动翻译桥（前台阻塞至进程结束）。
run_translate_foreground() {
  if port_in_use 8787; then
    echo "端口 8787 已在监听，跳过翻译桥。"
    if [[ -n "${MCP_PID:-}" ]]; then
      echo "本脚本已启动 MCP (PID $MCP_PID)，按 Control+C 可结束 MCP。"
      wait "$MCP_PID"
    else
      echo "可直接关闭本窗口。"
    fi
    return 0
  fi
  ensure_python_deps_translate
  cd "$BACKEND" || exit 1
  exec "$PYTHON" translate_service.py
}

# 启动翻译桥（后台）。
start_translate_daemon() {
  if port_in_use 8787; then
    echo "端口 8787 已在监听，跳过翻译桥。"
    return 1
  fi
  ensure_python_deps_translate
  mkdir -p "$LOG_DIR"
  cd "$BACKEND" || exit 1
  "$PYTHON" translate_service.py >>"$LOG_DIR/translate-bridge.log" 2>&1 &
  echo "翻译桥已启动 (PID $!)，日志: $LOG_DIR/translate-bridge.log"
  return 0
}

cleanup_mcp() {
  if [[ -n "${MCP_PID:-}" ]] && kill -0 "$MCP_PID" 2>/dev/null; then
    echo "正在结束 MCP (PID $MCP_PID) …"
    kill "$MCP_PID" 2>/dev/null || true
    wait "$MCP_PID" 2>/dev/null || true
  fi
}

run_foreground() {
  require_backend
  echo "=============================================="
  echo "一键启动：MCP WebSocket (9509) + 翻译桥 (8787)"
  echo "=============================================="
  echo "3.0 目录: $ROOT_3"
  echo "Python: $PYTHON"
  if [[ "$PYTHON" != "$BACKEND/.venv/bin/python3" ]] && [[ "$(uname -s 2>/dev/null)" == "Darwin" ]] && [[ "$(uname -m 2>/dev/null)" == "arm64" ]]; then
    echo "提示：Apple Silicon 若出现 pydantic_core「架构不匹配」，请先双击「⑤ 创建虚拟环境并安装依赖-3.0.command」。"
  fi
  echo "停止：在本窗口按 Control + C（将结束翻译桥并尝试结束本脚本启动的 MCP）"
  echo ""

  if start_mcp_impl terminal; then
    trap cleanup_mcp EXIT INT TERM
  fi

  run_translate_foreground
}

run_daemon() {
  require_backend
  mkdir -p "$LOG_DIR"
  echo "[daemon] 日志目录: $LOG_DIR"
  echo "[daemon] Python: $PYTHON"

  local -a pids=()
  if start_mcp_impl file; then
    pids+=("$MCP_PID")
  fi
  if start_translate_daemon; then
    pids+=("$!")
  fi

  if [[ ${#pids[@]} -eq 0 ]]; then
    echo "[daemon] 9509 与 8787 均已占用，未启动新进程。"
    exit 0
  fi

  # 保持脚本存活，便于 launchd 管理单作业
  wait "${pids[@]}"
}

case "$MODE" in
  foreground | fg | "")
    run_foreground
    ;;
  daemon | launchd)
    run_daemon
    ;;
  *)
    echo "用法: $0 foreground|daemon" >&2
    exit 2
    ;;
esac
