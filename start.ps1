# 术语工坊快捷启动（PowerShell 版）：首次自动建 venv 装依赖，然后起服务并开浏览器
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv/Scripts/python.exe")) {
  Write-Host "首次运行：创建虚拟环境并安装依赖..."
  py -m venv .venv
  .\.venv\Scripts\pip.exe install -e ".[desktop]" --quiet
}
.\.venv\Scripts\python.exe launcher.py
