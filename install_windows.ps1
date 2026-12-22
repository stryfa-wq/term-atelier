# 术语工坊 Windows 安装脚本：把程序装到指定目录（默认 D:\TermAtelier），
# 并创建「桌面 + 开始菜单」快捷方式。数据（data\）跟着安装目录走。
#
# 用法（在项目文件夹里右键“使用 PowerShell 运行”，或 PowerShell 中执行）：
#   .\install_windows.ps1                          # 有 D 盘装 D:\TermAtelier，否则 C:\TermAtelier
#   .\install_windows.ps1 -InstallDir E:\Apps\TermAtelier
#   .\install_windows.ps1 -WithExe                 # 顺便构建 TermAtelier.exe，快捷方式直接指向 exe
param(
  [string]$InstallDir = "",
  [switch]$WithExe
)
$ErrorActionPreference = "Stop"
$src = $PSScriptRoot

if (-not $InstallDir) {
  if (Test-Path "D:\") { $InstallDir = "D:\TermAtelier" } else { $InstallDir = "C:\TermAtelier" }
}

Write-Host "安装到：$InstallDir"
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

# 复制程序（跳过虚拟环境/git/缓存；目标端已有 data\ 不会被覆盖）
$excludeDirs = @(".venv", ".git", "__pycache__", ".scratch", "build", "dist", "build-venv")
robocopy $src $InstallDir /E /XD $excludeDirs /XF "*.pyc" | Out-Null
if ($LASTEXITCODE -ge 8) { throw "复制失败（robocopy 退出码 $LASTEXITCODE）" }
$global:LASTEXITCODE = 0

Set-Location $InstallDir

# 虚拟环境 + 依赖
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  Write-Host "创建虚拟环境并安装依赖（首次约 1-2 分钟，需要已装 Python 3.11+）..."
  py -m venv .venv
  .\.venv\Scripts\pip.exe install -e ".[desktop]" --quiet
}

if ($WithExe) {
  .\build_exe.ps1
  Copy-Item "dist\TermAtelier.exe" (Join-Path $InstallDir "TermAtelier.exe") -Force
}
$exe = Join-Path $InstallDir "TermAtelier.exe"

# 快捷方式：桌面 + 开始菜单（后台无窗口版 + 带日志窗口版）
$ws = New-Object -ComObject WScript.Shell
function New-Shortcut([string]$path, [string]$target, [string]$argLine, [string]$desc) {
  $lnk = $ws.CreateShortcut($path)
  $lnk.TargetPath = $target
  $lnk.Arguments = $argLine
  $lnk.WorkingDirectory = $InstallDir
  $lnk.Description = $desc
  # 快捷方式用应用图标（墨绿「术」），不再显示 pythonw 通用图标
  $ico = Join-Path $InstallDir "assets\term-atelier.ico"
  if (Test-Path $ico) { $lnk.IconLocation = $ico }
  $lnk.Save()
}
$desktop = [Environment]::GetFolderPath("Desktop")
$startDir = Join-Path ([Environment]::GetFolderPath("Programs")) "术语工坊"
New-Item -ItemType Directory -Force -Path $startDir | Out-Null

$pyw = Join-Path $InstallDir ".venv\Scripts\pythonw.exe"
$py = Join-Path $InstallDir ".venv\Scripts\python.exe"
if (Test-Path $exe) {
  # 有 exe：快捷方式直接指向独立单文件程序（数据读 exe 旁 data\）
  New-Shortcut (Join-Path $desktop "术语工坊.lnk") $exe "" "术语工坊（独立程序 TermAtelier.exe）"
  New-Shortcut (Join-Path $startDir "术语工坊.lnk") $exe "" "术语工坊（独立程序 TermAtelier.exe）"
} else {
  New-Shortcut (Join-Path $desktop "术语工坊.lnk") $pyw "launcher.py" "启动术语工坊（独立桌面窗口）"
  New-Shortcut (Join-Path $startDir "术语工坊.lnk") $pyw "launcher.py" "启动术语工坊（独立桌面窗口）"
}
New-Shortcut (Join-Path $desktop "术语工坊-日志.lnk") $py "launcher.py" "带日志窗口启动术语工坊"
New-Shortcut (Join-Path $startDir "术语工坊-日志.lnk") $py "launcher.py" "带日志窗口启动术语工坊"

Write-Host ""
if (Test-Path $exe) {
  Write-Host "完成！桌面「术语工坊」直接启动独立程序 $exe（关窗口即退出）。"
} else {
  Write-Host "完成！桌面已创建「术语工坊」（独立桌面窗口，关窗口即退出）和「术语工坊-日志」。"
  Write-Host "想要单文件 exe：重跑 .\install_windows.ps1 -WithExe，或直接 .\build_exe.ps1。"
}
Write-Host "数据在安装目录的 data\ 文件夹；卸载 = 删除 $InstallDir 和快捷方式。"
