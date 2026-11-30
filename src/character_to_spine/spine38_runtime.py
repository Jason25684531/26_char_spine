"""以官方 Spine 3.8 runtime（Skeleton Viewer 3.8.99 jar 內的 spine-libgdx）取樣骨頭世界變換。

取樣器 class 隨 Skill 發佈（tools/spine38-sampler.jar，只含本專案程式）；runtime 本身在執行時
從使用者機器上的 Viewer jar 連結，因此只需要 JRE。
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

VIEWER_SHA256 = "754b7d396ede3d7bba2daf898e601e31e9f6d4b89a8eec75410c0b07c4cddeea"
VIEWER_JAR = "skeletonViewer-3.8.99.jar"
SAMPLER_JAR = Path(__file__).parent / "tools" / "spine38-sampler.jar"
SAMPLER_MAIN = "com.esotericsoftware.spine.Sampler"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_java(env):
    from .doctor import shared_runtime
    if env.get("C2S_JAVA"):
        return env["C2S_JAVA"]
    portable = sorted((shared_runtime().parent / "java").glob("**/bin/java.exe"))
    if portable:
        return str(portable[0])
    found = shutil.which("java", path=env.get("PATH"))
    if found:
        return found
    pf = env.get("ProgramFiles") or env.get("PROGRAMFILES") or r"C:\Program Files"
    for pattern in (r"Eclipse Adoptium\*\bin\java.exe", r"Java\*\bin\java.exe"):
        hits = sorted(glob.glob(os.path.join(pf, pattern)), reverse=True)  # 新版號排前面
        if hits:
            return hits[0]
    return None


def _java_version(java):
    try:
        r = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    line = (r.stderr or r.stdout).strip().splitlines()
    return line[0] if line else None


def detect(env=None):
    """找 Java 與 Viewer jar：{"java", "java_version", "jar", "jar_ok"}。"""
    env = os.environ if env is None else env
    from .doctor import shared_runtime
    java = _find_java(env)
    if java and not Path(java).is_file():
        java = None
    jar = env.get("C2S_SKELETON_VIEWER") or str(shared_runtime().parent / "viewer" / VIEWER_JAR)
    jar = jar if Path(jar).is_file() else None
    return {"java": java, "java_version": _java_version(java) if java else None,
            "jar": jar, "jar_ok": bool(jar) and _sha256(jar) == VIEWER_SHA256}


def sample(json_path, fps=60, env=None, times=None):
    """回傳取樣結果（見 tools/spine38-sampler/Sampler.java）；缺元件為 BLOCKED，解析失敗為 FAIL。
    times={動畫名: [秒, ...]} 時，列出的動畫改在這些時間取樣（其餘仍用 fps 格點＋結尾）。"""
    info = detect(env)
    missing = []
    if not info["java"]:
        missing.append("找不到 Java（設定 C2S_JAVA，或安裝 JRE 8 以上）")
    if not info["jar"]:
        missing.append(f"找不到 Spine Skeleton Viewer 3.8.99 jar（設定 C2S_SKELETON_VIEWER）")
    elif not info["jar_ok"]:
        missing.append(f"Viewer jar 的 SHA-256 不是 3.8.99 官方版本：{info['jar']}")
    if not SAMPLER_JAR.is_file():
        missing.append(f"缺少取樣器 {SAMPLER_JAR}（執行 tools/spine38-sampler/build.cmd）")
    if missing:
        return {"status": "BLOCKED", "detail": "；".join(missing)}
    path = Path(json_path).resolve()
    # 路徑可能含系統字碼頁（cp950）無法表示的字，Java 命令列參數會壞掉：以所在資料夾為 cwd，只傳檔名
    cmd = [info["java"], "-cp", os.pathsep.join([info["jar"], str(SAMPLER_JAR)]), SAMPLER_MAIN, path.name, str(fps)]
    stdin = None
    if times:
        cmd.append("-")
        stdin = "".join(f"{n}\t{' '.join(repr(float(t)) for t in ts)}\n" for n, ts in times.items()).encode("utf-8")
    try:
        r = subprocess.run(cmd, cwd=path.parent, input=stdin, capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        return {"status": "FAIL", "detail": f"取樣器無法執行：{e}"}
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip().splitlines()
        return {"status": "FAIL", "detail": f"官方 3.8 runtime 解析失敗：{path.name}：" + " / ".join(err[:5])}
    try:
        return json.loads(r.stdout.decode("utf-8"))
    except ValueError as e:
        return {"status": "FAIL", "detail": f"取樣器輸出不是 JSON：{e}"}
