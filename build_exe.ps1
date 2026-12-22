# 在 Windows 上构建单文件 exe：dist\TermAtelier.exe（双击即用，独立桌面窗口，非浏览器）
# 前置：已安装 Python 3.11+。脚本会在 build-venv 里装 pyinstaller + pywebview，不污染项目 venv。
Set-Location $PSScriptRoot
if (-not (Test-Path "build-venv/Scripts/python.exe")) {
  py -m venv build-venv
}
.\build-venv\Scripts\pip.exe install -e ".[desktop]" pyinstaller --quiet
# --noconsole：无黑色控制台；关窗口即整个退出。--collect-all webview：打包原生窗口引擎。
.\build-venv\Scripts\pyinstaller.exe --onefile --noconsole --name TermAtelier `
  --icon "assets\term-atelier.ico" `
  --collect-all term_atelier --collect-all webview launcher.py
Write-Host ""
Write-Host "完成：dist\TermAtelier.exe"
Write-Host "独立窗口版：双击 exe 直接开「术语工坊」桌面窗口（Windows 自带 WebView2 渲染，不是浏览器）。"
Write-Host "便携用法：新建一个文件夹，放入 TermAtelier.exe + assets\ + plugins\（可选）+ data\（可选，放已有数据），双击 exe 即可。"
Write-Host "若窗口引擎异常会自动回退浏览器模式；调试时设环境变量 TA_BROWSER=1 强制浏览器。"
