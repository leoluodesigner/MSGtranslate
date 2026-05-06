#!/bin/bash
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"
BACKEND="$ROOT/backend"

echo "=============================================="
echo "③ 启动翻译服务 3.0（性能优化版）"
echo "=============================================="
echo "目录: $BACKEND"
echo "停止服务：在本窗口按 Control + C"
echo ""

if [ ! -d "$BACKEND" ]; then
  echo "错误：找不到 backend 目录 -> $BACKEND"
  read -r -p "按回车键退出..."
  exit 1
fi

cd "$BACKEND"

if [ ! -f ".env" ]; then
  echo "错误：找不到 .env，请先在 3.0/backend 配置火山密钥。"
  read -r -p "按回车键退出..."
  exit 1
fi

if [ -x ".venv/bin/python3" ]; then
  PYTHON=".venv/bin/python3"
  echo "使用虚拟环境: $BACKEND/.venv"
else
  PYTHON="python3"
  echo "未检测到 .venv，使用系统 python3（Apple Silicon 若报架构错误请先运行「⑤ 创建虚拟环境」）"
fi

if ! "$PYTHON" -c "import dotenv, fastapi, uvicorn, pydantic, websockets; import volcenginesdktranslate20250301" 2>/dev/null; then
  echo "检测到依赖缺失，正在安装 requirements.txt ..."
  "$PYTHON" -m pip install -r requirements.txt || {
    echo "依赖安装失败，请检查网络后重试；Apple Silicon 建议先双击「⑤ 创建虚拟环境」。"
    read -r -p "按回车键退出..."
    exit 1
  }
fi

# 可通过环境变量覆盖并发：MGO_EXTRACT_CONCURRENCY / MGO_APPLY_CONCURRENCY
export MGO_EXTRACT_CONCURRENCY="${MGO_EXTRACT_CONCURRENCY:-12}"
export MGO_APPLY_CONCURRENCY="${MGO_APPLY_CONCURRENCY:-12}"

echo "当前并发配置:"
echo "  MGO_EXTRACT_CONCURRENCY=$MGO_EXTRACT_CONCURRENCY"
echo "  MGO_APPLY_CONCURRENCY=$MGO_APPLY_CONCURRENCY"
echo ""
echo "服务启动中..."
echo ""

"$PYTHON" translate_service.py

echo ""
echo "服务已结束。"
read -r -p "按回车键退出..."
