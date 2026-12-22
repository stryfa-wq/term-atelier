@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 首次运行：创建虚拟环境并安装依赖含桌面窗口组件（需已安装 Python 3.11+，来自 python.org 或 Microsoft Store）...
  py -m venv .venv 2>nul || python -m venv .venv || (echo 未找到 Python，请先安装 Python 3.11+ 后重试 & pause & exit /b 1)
  call ".venv\Scripts\activate.bat"
  pip install -e ".[desktop]" --quiet --disable-pip-version-check
) else (
  call ".venv\Scripts\activate.bat"
)
python launcher.py
pause
