<#
Character-to-Spine 一鍵安裝（Windows PowerShell 5.1 以上，不需要系統管理員權限）。

  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1              安裝或更新（更新前先把舊版整個備份到 <BackupRoot>\<時間>\）
  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Restore     還原到最近一次備份的 Skill（目前的版本也先備份）
  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Uninstall   移除
  c2s 本身由 Character-to-Spine APP（安裝檔）或可攜版提供；本 Skill 只放說明與啟動器，不建立執行環境
  加上 -SeeThrough：另外安裝本機 See-through 圖層分解（NVIDIA GPU 8 GB 以上，約 14 GB：環境 8 GB、模型 5.4 GB 於第一次執行時下載）
  加上 -Inpaint：另外安裝本機補圖模型 MI-GAN（只用 CPU，模型約 28 MB、onnxruntime 環境約 150 MB）
  加上 -Viewer：另外安裝官方 Skeleton Viewer 3.8.99（約 2 MB）；機器上沒有 Java 時一併下載可攜式 Temurin 17 JRE（約 44 MB）
  加上 -Viewer -ViewerJar <路徑>：改用自己已下載的 skeletonViewer-3.8.99.jar（核對 SHA-256 後複製，不下載）

只寫入三個位置：<SkillRoot>\character-to-spine（Codex）、<ClaudeSkillRoot>\character-to-spine（該資料夾已存在時，Claude Code）、
<BackupRoot>（更新前的舊版 Skill）；-Viewer 另寫入 <RuntimeRoot 的上層>\viewer 與 \java。不刪除既有 Skill 資料夾裡的 .venv，
不下載或安裝 Spine、Codex，不更改執行原則或任何安全設定。
#>
param(
    [string]$SkillRoot = (Join-Path $HOME '.agents\skills'),
    [string]$ClaudeSkillRoot = (Join-Path $HOME '.claude\skills'),
    [string]$RuntimeRoot = (Join-Path $env:LOCALAPPDATA 'character-to-spine\runtime'),
    [string]$BackupRoot = (Join-Path $env:LOCALAPPDATA 'character-to-spine\skill-backups'),
    [switch]$Uninstall,
    [switch]$Restore,
    [switch]$SeeThrough,
    [string]$SeeThroughRoot = $(if ($env:C2S_SEETHROUGH) { $env:C2S_SEETHROUGH } else { Join-Path $env:LOCALAPPDATA 'character-to-spine\seethrough' }),
    [switch]$Inpaint,
    [string]$InpaintRoot = $(if ($env:C2S_INPAINT) { $env:C2S_INPAINT } else { Join-Path $env:LOCALAPPDATA 'character-to-spine\inpaint' }),
    [switch]$Viewer,
    [string]$ViewerJar = ''
)
$SeeThroughCommit = 'fc4440db7c076518e313f378e28b1504e9886a95'  # 實測通過的官方 commit（docs/acceptance/v1.3.0/hardware.json）
# MI-GAN（Picsart AI Research，程式與權重皆 MIT）官方 README 指向的 ONNX pipeline。固定 revision，下載後核對 SHA-256
# （與 character_to_spine/inpaint.py 的 MODEL_SHA256 相同；授權見 docs/acceptance/v1.4.1/LICENSES.md）
$InpaintModelUrl = 'https://huggingface.co/andraniksargsyan/migan/resolve/406830d0fa60666da0071c342ad2fbc8f30c5c64/migan_pipeline_v2.onnx'
$InpaintModelSha = '6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b'
$InpaintPackages = @('onnxruntime==1.32.0', 'numpy==2.4.6', 'pillow==13.0.0')

# 官方 Skeleton Viewer 3.8.99（Esoteric Software，不隨發佈包散布）。SHA-256 與 character_to_spine/spine38_runtime.py 的 VIEWER_SHA256 相同
$ViewerUrl = 'https://esotericsoftware.com/files/sv/skeletonViewer-3.8.99.jar'
$ViewerSha = '754b7d396ede3d7bba2daf898e601e31e9f6d4b89a8eec75410c0b07c4cddeea'
# 可攜式 Java：Eclipse Temurin 17 JRE（GPLv2 + Classpath Exception），版本與雜湊取自 api.adoptium.net 並固定
$JreName = 'jdk-17.0.21.1+2-jre'
$JreUrl = 'https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip'
$JreSha = '739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795'
# 與 doctor.shared_runtime().parent 相同：RuntimeRoot 被改向時，viewer 與 java 跟著它的上層走
$SharedRoot = Split-Path -Parent $RuntimeRoot
$ViewerDir = Join-Path $SharedRoot 'viewer'
$JavaDir = Join-Path $SharedRoot 'java'

function Get-Sha256($path) { (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash.ToLower() }

function Find-Java {
    if ($env:C2S_JAVA -and (Test-Path -LiteralPath $env:C2S_JAVA)) { return $env:C2S_JAVA }
    $own = Get-ChildItem -Path (Join-Path $JavaDir '*\bin\java.exe') -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($own) { return $own.FullName }
    $cmd = Get-Command java -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($d in 'Eclipse Adoptium', 'Java') {
        $hit = Get-ChildItem -Path (Join-Path $env:ProgramFiles "$d\*\bin\java.exe") -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

function Install-Viewer {
    $ProgressPreference = 'SilentlyContinue'  # PowerShell 5.1 的進度列會讓大檔下載慢數十倍
    New-Item -ItemType Directory -Force -Path $ViewerDir | Out-Null
    $jar = Join-Path $ViewerDir 'skeletonViewer-3.8.99.jar'
    if ((Test-Path -LiteralPath $jar) -and (Get-Sha256 $jar) -eq $ViewerSha) {
        Write-Host "Skeleton Viewer 3.8.99 已是最新：$jar"
    } else {
        $part = "$jar.part"
        if ($ViewerJar) {
            if (-not (Test-Path -LiteralPath $ViewerJar)) { Write-Host "找不到 -ViewerJar 指定的檔案：$ViewerJar"; return 1 }
            Copy-Item -LiteralPath $ViewerJar -Destination $part -Force
        } else {
            Write-Host "下載官方 Skeleton Viewer 3.8.99（約 2 MB）：$ViewerUrl"
            try { Invoke-WebRequest -UseBasicParsing -Uri $ViewerUrl -OutFile $part } catch {
                Remove-Item -LiteralPath $part -ErrorAction SilentlyContinue
                Write-Host "Skeleton Viewer 下載失敗：$($_.Exception.Message)。請確認網路後重新執行 install.ps1 -Viewer，或從官網下載後用 -ViewerJar <路徑> 指定"
                return 1
            }
        }
        $got = Get-Sha256 $part
        if ($got -ne $ViewerSha) {
            Remove-Item -LiteralPath $part
            Write-Host "Skeleton Viewer 的 SHA-256 不符（$got，應為 $ViewerSha），已刪除：檔案不完整或不是官方 3.8.99 版。請重新執行 install.ps1 -Viewer，或改用官方原始檔 -ViewerJar <路徑>"
            return 1
        }
        Move-Item -LiteralPath $part -Destination $jar -Force
        Write-Host "Skeleton Viewer 3.8.99 已安裝：$jar"
    }
    $java = Find-Java
    if ($java) { Write-Host "Java：沿用 $java（不下載）"; return 0 }
    New-Item -ItemType Directory -Force -Path $JavaDir | Out-Null
    $zip = Join-Path $JavaDir "$JreName.zip"
    Write-Host "下載可攜式 Java（Temurin $JreName，約 44 MB）"
    $part = "$zip.part"
    try { Invoke-WebRequest -UseBasicParsing -Uri $JreUrl -OutFile $part } catch {
        Remove-Item -LiteralPath $part -ErrorAction SilentlyContinue
        Write-Host "Java 下載失敗：$($_.Exception.Message)。請確認網路後重新執行 install.ps1 -Viewer，或自行安裝 Java 8 以上後設定使用者環境變數 C2S_JAVA 指向 java.exe"
        return 1
    }
    $got = Get-Sha256 $part
    if ($got -ne $JreSha) {
        Remove-Item -LiteralPath $part
        Write-Host "Java 壓縮檔的 SHA-256 不符（$got，應為 $JreSha），已刪除：請確認網路後重新執行 install.ps1 -Viewer"
        return 1
    }
    Move-Item -LiteralPath $part -Destination $zip -Force  # Expand-Archive 只接受 .zip 副檔名
    Expand-Archive -LiteralPath $zip -DestinationPath $JavaDir -Force
    Remove-Item -LiteralPath $zip
    Write-Host "可攜式 Java 已安裝：$(Join-Path $JavaDir "$JreName\bin\java.exe")（不改 PATH）"
    return 0
}

function Install-Inpaint {
    $venv = Join-Path $InpaintRoot 'venv'
    $vpy = Join-Path $venv 'Scripts\python.exe'
    $model = Join-Path $InpaintRoot 'migan_pipeline_v2.onnx'
    $stamp = Join-Path $venv 'c2s-inpaint.txt'
    $want = "$InpaintModelSha $($InpaintPackages -join ' ')"
    New-Item -ItemType Directory -Force -Path $InpaintRoot | Out-Null
    Copy-Item -LiteralPath (Join-Path $Src 'scripts\inpaint_run.py') -Destination (Join-Path $InpaintRoot 'run.py') -Force
    if (-not (Test-Path -LiteralPath $model) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $model).Hash.ToLower() -ne $InpaintModelSha) {
        $part = "$model.part"
        Write-Host '下載 MI-GAN 模型（約 28 MB）'
        try { Invoke-WebRequest -UseBasicParsing -Uri $InpaintModelUrl -OutFile $part } catch { Write-Host "下載失敗：$($_.Exception.Message)"; return 1 }
        $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $part).Hash.ToLower()
        if ($got -ne $InpaintModelSha) { Remove-Item -LiteralPath $part; Write-Host "模型檔的 SHA-256 不符（$got），已刪除：請確認網路後重新執行"; return 1 }
        Move-Item -LiteralPath $part -Destination $model -Force
    }
    if ((Test-Path -LiteralPath $vpy) -and (Test-Path -LiteralPath $stamp) -and (Get-Content -Raw -LiteralPath $stamp).Trim() -eq $want) {
        Write-Host "本機補圖模型已是最新：$InpaintRoot"
        return 0
    }
    if (-not (Test-Path -LiteralPath $vpy)) { & $py -m venv $venv | Out-Host }
    & $vpy -m pip install --disable-pip-version-check -q @InpaintPackages | Out-Host
    if ($LASTEXITCODE) { Write-Host '本機補圖模型的套件安裝失敗：請確認網路後重新執行（模型檔已下載的會沿用）'; return 1 }
    [IO.File]::WriteAllText($stamp, $want)
    Write-Host "本機補圖模型已安裝：$InpaintRoot（MI-GAN，CPU；角色圖片只在本機處理）"
    return 0
}

function Install-SeeThrough {
    $repo = Join-Path $SeeThroughRoot 'repo'
    $venv = Join-Path $SeeThroughRoot 'venv'
    $vpy = Join-Path $venv 'Scripts\python.exe'
    $req = Join-Path $Src 'seethrough-requirements.txt'
    $stamp = Join-Path $venv 'c2s-seethrough.txt'
    $want = "$SeeThroughCommit $((Get-FileHash -Algorithm SHA256 -LiteralPath $req).Hash.ToLower().Substring(0, 16))"
    if ((Test-Path -LiteralPath $vpy) -and (Test-Path -LiteralPath $stamp) -and (Get-Content -Raw -LiteralPath $stamp).Trim() -eq $want) {
        Write-Host "See-through 已是最新（commit $($SeeThroughCommit.Substring(0, 10))）：$SeeThroughRoot"
        return 0
    }
    $drive = (Get-Item -LiteralPath (Split-Path -Qualifier $SeeThroughRoot)).PSDrive
    if (-not (Test-Path -LiteralPath $venv) -and $drive.Free -lt 15GB) {
        Write-Host "磁碟 $($drive.Name): 只剩 $([math]::Round($drive.Free / 1GB, 1)) GB，See-through 需要約 15 GB。可用 -SeeThroughRoot 指定其他磁碟（並設定使用者環境變數 C2S_SEETHROUGH）"
        return 1
    }
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Write-Host '找不到 git：請安裝 Git for Windows 後重新執行'; return 1 }
    $py312 = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
    if ($LASTEXITCODE -or -not $py312) { Write-Host 'See-through 需要 Python 3.12（官方環境）：請安裝後重新執行'; return 1 }
    New-Item -ItemType Directory -Force -Path $SeeThroughRoot | Out-Null
    if (-not (Test-Path -LiteralPath (Join-Path $repo '.git'))) { & git clone --quiet https://github.com/shitagaki-lab/see-through $repo }
    & git -C $repo fetch --quiet --depth 1 origin $SeeThroughCommit
    & git -C $repo checkout --quiet $SeeThroughCommit
    if ($LASTEXITCODE) { Write-Host "取得 See-through commit $SeeThroughCommit 失敗：請確認網路"; return 1 }
    if (-not (Test-Path -LiteralPath $vpy)) { & $py312 -m venv $venv }
    Write-Host 'Install torch 2.8.0+cu128 與推論套件（數 GB，需要 10～30 分鐘）'
    & $vpy -m pip install --disable-pip-version-check -q --no-cache-dir torch==2.8.0+cu128 torchvision==0.23.0+cu128 --index-url https://download.pytorch.org/whl/cu128
    & $vpy -m pip install --disable-pip-version-check -q --no-cache-dir -r $req
    & $vpy -m pip install --disable-pip-version-check -q --no-cache-dir --no-deps -e (Join-Path $repo 'common')
    if ($LASTEXITCODE) { Write-Host 'See-through 套件安裝失敗：請確認網路後重新執行（已完成的部分會沿用）'; return 1 }
    [IO.File]::WriteAllText($stamp, $want)
    Write-Host "See-through 已安裝：$SeeThroughRoot（模型權重在第一次分解時下載到 hf_cache，角色圖片只在本機處理）"
    return 0
}

# 被代理工具擷取輸出時統一用 UTF-8，與 c2s 的輸出一致（直接在主控台執行時不動）
if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = [Text.Encoding]::UTF8 }

$Name = 'character-to-spine'
$Src = $PSScriptRoot

if ($Uninstall) {
    foreach ($p in @((Join-Path $SkillRoot $Name), (Join-Path $ClaudeSkillRoot $Name))) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force; Write-Host "已移除 $p" }
    }
    # 只刪自己建立的 .venv，RuntimeRoot 被指到別的資料夾時不會連帶刪掉其他檔案
    $venv = Join-Path $RuntimeRoot '.venv'
    if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force; Write-Host "已移除 $venv" }
    if ((Test-Path -LiteralPath $RuntimeRoot) -and -not (Get-ChildItem -LiteralPath $RuntimeRoot -Force)) { Remove-Item -LiteralPath $RuntimeRoot }
    if ($SeeThrough) {  # 只刪 See-through 自己的三個資料夾（含已下載的模型權重）
        foreach ($d in 'repo', 'venv', 'hf_cache', 'cache') {
            $p = Join-Path $SeeThroughRoot $d
            if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force; Write-Host "已移除 $p" }
        }
    }
    if ($Inpaint) {  # 只刪本機補圖模型自己的檔案
        foreach ($d in 'venv', 'run.py', 'migan_pipeline_v2.onnx') {
            $p = Join-Path $InpaintRoot $d
            if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force; Write-Host "已移除 $p" }
        }
    }
    # Viewer：資料夾裡有官方 jar 才是本 Skill 建立的；Java 只刪自己下載的 JRE（機器原有的 Java 不動）
    if (Test-Path -LiteralPath (Join-Path $ViewerDir 'skeletonViewer-3.8.99.jar')) { Remove-Item -LiteralPath $ViewerDir -Recurse -Force; Write-Host "已移除 $ViewerDir" }
    $jre = Join-Path $JavaDir $JreName
    if (Test-Path -LiteralPath $jre) { Remove-Item -LiteralPath $jre -Recurse -Force; Write-Host "已移除 $jre" }
    if ((Test-Path -LiteralPath $JavaDir) -and -not (Get-ChildItem -LiteralPath $JavaDir -Force)) { Remove-Item -LiteralPath $JavaDir }
    Write-Host '移除完成。專案資料夾、圖片與輸出沒有變動。'
    exit 0
}

function Find-Python {
    foreach ($c in 'py -3', 'python') {
        $exe = ($c -split ' ')[0]
        $pre = @($c -split ' ' | Select-Object -Skip 1)
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        $out = & $exe @pre -c "import sys; print(sys.executable if sys.version_info >= (3, 11) else '')"
        if ($LASTEXITCODE -eq 0 -and $out) { return "$($out | Select-Object -Last 1)".Trim() }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host '找不到 Python 3.11 以上。請從 https://www.python.org/downloads/ 安裝（安裝時勾選「Add python.exe to PATH」），再重新執行本指令。'
    exit 1
}
Write-Host "Python：$py"

# (備份用的標籤, 安裝位置)
$targets = @(, @('agents', (Join-Path $SkillRoot $Name)))
if (Test-Path -LiteralPath $ClaudeSkillRoot -PathType Container) { $targets += , @('claude', (Join-Path $ClaudeSkillRoot $Name)) }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'

function Backup-Skill($label, $path) {
    # 不含 .venv（太大、也不是 Skill 內容；原資料夾的 .venv 不動）；備份放在 Skill 資料夾外，Agent 不會把它當成另一個 Skill 載入
    $dst = Join-Path $BackupRoot "$stamp\$label\$Name"
    $null = robocopy $path $dst /E /XD .venv /NFL /NDL /NJH /NJS /NP
    if ($LASTEXITCODE -ge 8) { Write-Host "備份 $path 失敗（robocopy 結束碼 $LASTEXITCODE），沒有更動"; exit 1 }
    Write-Host "已備份 $path → $dst"
}

$KeepBackups = 5
function Remove-OldBackups {
    # 只留最近 $KeepBackups 份；只刪名稱符合本腳本時間戳格式的資料夾，BackupRoot 裡其他東西不碰
    $own = Get-ChildItem -LiteralPath $BackupRoot -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^\d{8}-\d{6}-\d{3}$' } | Sort-Object Name
    foreach ($old in @($own | Select-Object -SkipLast $KeepBackups)) { Remove-Item -LiteralPath $old.FullName -Recurse -Force; Write-Host "已刪除過舊的備份 $($old.FullName)" }
}

if ($Restore) {
    $last = Get-ChildItem -LiteralPath $BackupRoot -Directory -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
    if (-not $last) { Write-Host "沒有可還原的備份：$BackupRoot"; exit 1 }
    foreach ($t in $targets) {
        $from = Join-Path $last.FullName "$($t[0])\$Name"
        if (-not (Test-Path -LiteralPath $from)) { continue }
        if (Test-Path -LiteralPath $t[1]) { Backup-Skill $t[0] $t[1] }  # 目前的版本也留一份：還原之後還能再還原
        $null = robocopy $from $t[1] /MIR /XD .venv /NFL /NDL /NJH /NJS /NP  # 目的地的 .venv 不刪
        if ($LASTEXITCODE -ge 8) { Write-Host "還原到 $($t[1]) 失敗（robocopy 結束碼 $LASTEXITCODE）"; exit 1 }
        Write-Host "已從 $from 還原到 $($t[1])"
    }
    Remove-OldBackups
    exit 0
}

foreach ($t in $targets) {
    if (Test-Path -LiteralPath $t[1]) { Backup-Skill $t[0] $t[1] }
    # /MIR 讓重複安裝與更新得到和來源相同的內容；目的地的 .venv 與暫存不刪也不複製
    $null = robocopy $Src $t[1] /MIR /XD .venv __pycache__ .c2s-runtime /XF .c2s-write-test /NFL /NDL /NJH /NJS /NP
    if ($LASTEXITCODE -ge 8) { Write-Host "複製 Skill 到 $($t[1]) 失敗（robocopy 結束碼 $LASTEXITCODE）"; exit 1 }
    Write-Host "Skill 已安裝到 $($t[1])"
}
Remove-OldBackups

if ($SeeThrough) {
    $code = Install-SeeThrough
    if ($code) { exit $code }
}

if ($Inpaint) {
    $code = Install-Inpaint
    if ($code) { exit $code }
}

$viewerCode = 0  # Viewer 失敗不中斷：Skill 與執行環境照常安裝，最後以結束碼 1 回報
if ($Viewer) { $viewerCode = Install-Viewer }

Write-Host ''
Write-Host 'c2s 由 Character-to-Spine APP 或可攜版提供；Skill 會自己找到它並核對版本，找不到時說明要安裝什麼。'
exit $viewerCode
