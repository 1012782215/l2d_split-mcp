$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Parent = Split-Path -Parent $Root
$ParentDoc = Join-Path $Parent "doc\notes\02-art-split.md"
if (Test-Path $ParentDoc) {
    $ProjectRoot = $Parent
} else {
    $ProjectRoot = $Root
}
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if ($ProjectRoot -eq $Root) {
    $MaterialDir = Join-Path $Root "material"
} else {
    $MaterialDir = Join-Path $ProjectRoot "material"
}
$WorkspaceDir = Join-Path $Root "workspace"

function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($flag in @("-3.12", "-3.11", "-3.10", "-3")) {
            try {
                $exe = & py $flag -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $exe) { $candidates += $exe.Trim() }
            } catch {}
        }
    }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) { $candidates += $cmd.Source }
    }
    foreach ($exe in $candidates | Select-Object -Unique) {
        if (-not (Test-Path $exe)) { continue }
        try {
            $ok = & $exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
            if ($LASTEXITCODE -eq 0) { return $exe }
        } catch {}
    }
    throw "找不到 Python 3.10 或更高版本。请先安装 Python，并勾选 Add python.exe to PATH。"
}

Write-Host "l2d-split-mcp 安装开始"
$BasePython = Find-Python
Write-Host "使用 Python: $BasePython"

if (-not (Test-Path $VenvPython)) {
    & $BasePython -m venv (Join-Path $Root ".venv")
}
if (-not (Test-Path $VenvPython)) {
    throw "虚拟环境创建失败：$VenvPython"
}

& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $Root "requirements.txt")

New-Item -ItemType Directory -Force -Path $MaterialDir | Out-Null
New-Item -ItemType Directory -Force -Path $WorkspaceDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $WorkspaceDir "sessions") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $WorkspaceDir "previews") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $WorkspaceDir "exports") | Out-Null

$Server = Join-Path $Root "server.py"
$CursorConfig = @{
    mcpServers = @{
        "l2d-split-mcp" = @{
            command = $VenvPython
            args = @($Server)
            env = @{
                PYTHONUNBUFFERED = "1"
                PYTHONIOENCODING = "utf-8"
                L2D_MATERIAL_DIR = $MaterialDir
                L2D_WORKSPACE_DIR = $WorkspaceDir
            }
        }
    }
}
$OpenCodeConfig = @{
    mcp = @{
        "l2d-split-mcp" = @{
            type = "local"
            command = @($VenvPython, $Server)
            environment = @{
                PYTHONUNBUFFERED = "1"
                PYTHONIOENCODING = "utf-8"
                L2D_MATERIAL_DIR = $MaterialDir
                L2D_WORKSPACE_DIR = $WorkspaceDir
            }
        }
    }
}

function Write-JsonFile($Path, $Object) {
    $dir = Split-Path -Parent $Path
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $tmp = Join-Path $env:TEMP ("l2d-mcp-" + [guid]::NewGuid().ToString() + ".json")
    $Object | ConvertTo-Json -Depth 8 | Set-Content -Path $tmp -Encoding UTF8
    & $VenvPython -c "import json,sys; from pathlib import Path; p=Path(sys.argv[1]); data=json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig')); p.write_text(json.dumps(data, ensure_ascii=False, indent=2)+chr(10), encoding='utf-8')" $Path $tmp
    Remove-Item $tmp -Force
}

Write-JsonFile (Join-Path $Root "hosts\cursor.mcp.json") $CursorConfig
Write-JsonFile (Join-Path $Root "hosts\claude_desktop_config.json") $CursorConfig
Write-JsonFile (Join-Path $Root "hosts\opencode.json") $OpenCodeConfig
Write-JsonFile (Join-Path $Root ".cursor\mcp.json") $CursorConfig
if ($ProjectRoot -ne $Root) {
    Write-JsonFile (Join-Path $ProjectRoot ".cursor\mcp.json") $CursorConfig
}

$SkillSrc = Join-Path $Root "skill\SKILL.md"
$SkillDstDirs = @((Join-Path $Root ".cursor\skills\l2d-split-mcp"))
if ($ProjectRoot -ne $Root) {
    $SkillDstDirs += (Join-Path $ProjectRoot ".cursor\skills\l2d-split-mcp")
}
if (Test-Path $SkillSrc) {
    foreach ($SkillDstDir in $SkillDstDirs) {
        New-Item -ItemType Directory -Force -Path $SkillDstDir | Out-Null
        Copy-Item $SkillSrc (Join-Path $SkillDstDir "SKILL.md") -Force
    }
}

& $VenvPython -c @"
import json, subprocess, sys
from pathlib import Path
root = Path(r'$Root')
proc = subprocess.Popen([sys.executable, str(root / 'server.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
raw = json.dumps({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'install','version':'0.3.0'}}}, ensure_ascii=False).encode('utf-8')
proc.stdin.write(f'Content-Length: {len(raw)}\r\n\r\n'.encode('ascii') + raw)
proc.stdin.flush()
headers = {}
while True:
    line = proc.stdout.readline()
    if line in (b'\r\n', b'\n'):
        break
    key, value = line.decode('ascii').split(':', 1)
    headers[key.strip().lower()] = value.strip()
body = json.loads(proc.stdout.read(int(headers['content-length'])).decode('utf-8'))
proc.kill()
assert body['result']['serverInfo']['name'] == 'l2d-split-mcp'
print('MCP handshake ok', body['result']['serverInfo']['version'])
"@

Write-Host "安装完成"
Write-Host "Cursor MCP: $(Join-Path $Root '.cursor\mcp.json')（只发插件包时请用 Cursor 打开 split-mcp 文件夹）"
if ($ProjectRoot -ne $Root) {
    Write-Host "上级项目 MCP: $(Join-Path $ProjectRoot '.cursor\mcp.json')"
}
Write-Host "使用说明: $(Join-Path $Root 'docs\用户使用指南.md')  或助手调用 split_knowledge topic=user-guide"
Write-Host "任意可读取的 PSD 路径都可以直接打开，不必先放进固定目录。"
