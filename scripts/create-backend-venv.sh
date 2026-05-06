#!/usr/bin/env bash
#
# 在 3.0/backend 下创建 .venv 并安装 requirements.txt。
# 用于 Apple Silicon：避免系统全局 site-packages 里混入 x86_64 的 pydantic_core 等导致 ImportError。
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$(cd "$SCRIPT_DIR/../backend" && pwd)"

if [[ ! -d "$BACKEND" ]]; then
  echo "错误：找不到 backend: $BACKEND" >&2
  exit 1
fi

cd "$BACKEND"

echo "将在目录创建虚拟环境: $BACKEND/.venv"
echo "使用解释器: $(command -v python3)"
echo ""

if [[ ! -x .venv/bin/python3 ]]; then
  python3 -m venv .venv
fi

./.venv/bin/python3 -m pip install -U pip
./.venv/bin/python3 -m pip install -r requirements.txt

echo ""
echo "完成。此后请用「① 一键启动」或「③ 启动翻译服务」；脚本会自动使用 .venv。"
if ! ./.venv/bin/python3 -c "import pydantic_core" 2>/dev/null; then
  echo "警告：pydantic_core 仍无法导入，请尝试删除本目录下 .venv 后重新运行本脚本。" >&2
  exit 1
fi
