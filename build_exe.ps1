# 在 Windows 上构建单文件 exe：dist\TermAtelier.exe（双击即用，数据放 exe 旁 data\ 文件夹）
# 前置：已安装 Python 3.11+。脚本会在 build-venv 里装 pyinstaller，不污染项目 venv。
Set-Location $PSScriptRoot
if (-not (Test-Path "build-venv/Scripts/python.exe")) {
  py -m venv build-venv
}
.\build-venv\Scripts\pip.exe install -e . pyinstaller --quiet
.\build-venv\Scripts\pyinstaller.exe --onefile --name TermAtelier --collect-all term_atelier launcher.py
# 想要「双击后不显示黑色控制台窗口」的版本，把上面一行换成（停止服务需到任务管理器结束进程）：
# .\build-venv\Scripts\pyinstaller.exe --onefile --noconsole --name TermAtelier --collect-all term_atelier launcher.py
Write-Host ""
Write-Host "完成：dist\TermAtelier.exe"
Write-Host "便携用法：新建一个文件夹，放入 TermAtelier.exe + plugins\（可选）+ data\（可选，放已有数据），双击 exe 即可。"
