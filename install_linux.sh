#!/usr/bin/env bash
# 把「术语工坊」加入应用菜单（并可拖到桌面）：不改系统，只写用户目录
set -e
cd "$(dirname "$0")"
chmod +x start.sh "术语工坊.desktop"
mkdir -p ~/.local/share/applications
cp "术语工坊.desktop" ~/.local/share/applications/term-atelier.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
echo "已加入应用菜单：搜索「术语工坊」即可启动。"
echo "想放桌面：把项目里的 术语工坊.desktop 拖到桌面，右键 →「允许启动/信任」。"
