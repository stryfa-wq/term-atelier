#!/usr/bin/env bash
# 术语工坊快捷启动（Linux/macOS）：首次自动建 venv 装依赖，然后起服务并开浏览器
set -e
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "首次运行：创建虚拟环境并安装依赖..."
  python3 -m venv .venv
  .venv/bin/pip install -e . --quiet
fi
exec .venv/bin/python launcher.py
