#!/bin/bash
# Apple Silicon / 多 Python 环境：在 backend/.venv 安装依赖，避免全局 site-packages 架构混用（如 x86_64 pydantic_core）。
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"
echo "=============================================="
echo "⑤ 创建虚拟环境并安装依赖（3.0 backend）"
echo "=============================================="
echo ""
bash "$ROOT/scripts/create-backend-venv.sh" || {
  echo ""
  read -r -p "未完成，按回车关闭窗口…"
  exit 1
}
echo ""
read -r -p "完成。按回车关闭窗口…"
