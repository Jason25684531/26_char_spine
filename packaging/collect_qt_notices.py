"""收集隨附 Qt 二進位檔內含的第三方元件授權 → packaging/licenses/Qt-third-party/（結果提交進版本庫）。

只在換 Qt（PySide6）版本時手動執行；建置（scripts/release/build_assistant.py）不執行它，只複製這裡已提交的檔案，
建置保持離線、可重現。

    python -I packaging/collect_qt_notices.py [--cache <暫存資料夾>]

下載的東西（全是公開原始檔，原樣存成位元組，不改寫）：
- GitHub API：qt/qtbase、qt/qtsvg、qt/qtimageformats 在 tag v<QT_VERSION> 的檔案樹，各一次請求
  （匿名每小時 60 次；被限流時可設環境變數 GITHUB_TOKEN）
- raw.githubusercontent.com：各 qt_attribution.json、它指到的授權檔，沒指檔案時用同一 repo 的 LICENSES/<SPDX>.txt
- opengl32sw.dll（Mesa llvmpipe，靜態連結 LLVM）的授權：Mesa（gitlab.freedesktop.org，tag mesa-<版本>）與
  LLVM（github.com/llvm/llvm-project，tag llvmorg-<版本>）；從原始檔取的是檔頭整段註解的原始位元組
請求只帶通用的 User-Agent，不帶本專案或使用者的任何資訊。--cache 指定時，下載過的檔案存在那裡，重跑不再下載。

換 Qt 版本時：
1. 改 QT_VERSION，確認 .venv 的 PySide6 是同一版（PySide6.QtCore.qVersion()）。
2. 執行；qt_attribution.json 出現 DECISIONS／DIR_DECISIONS 沒判斷過的元件時腳本會停下並列出，
   依 QtUsage 與官方 Windows MSVC 套件的 configure（bundled／system 選項、平台、模組）逐一補上收錄與否和理由。
3. QT_BINARIES 要等於 onedir 實際收錄的 Qt 檔（build_assistant.collect_licenses 會比對，缺了建置失敗）。
4. 用 opengl32sw.dll 內的字串（"Mesa x.y.z"、"LLVM x.y.z"）確認 MESA／LLVM 版本。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

QT_VERSION = "6.12.0"
TAG = f"v{QT_VERSION}"
REPOS = ("qtbase", "qtsvg", "qtimageformats")
MESA, LLVM = "11.2.2", "3.6.2"  # opengl32sw.dll 內的字串 "Mesa 11.2.2"、"LLVM 3.6.2"
OUT = Path(__file__).resolve().parent / "licenses" / "Qt-third-party"

INCLUDED, UNCONFIRMED, EXCLUDED = "收錄", "收錄（未確認是否編入）", "不適用"

# 隨附的每個 Qt 檔 → 編進它的第三方元件 Id。空的 = 已檢查，attribution 沒有列到它的第三方元件
QT_BINARIES = {
    "Qt6Core.dll": ("blake2", "doubleconversion", "easing", "md4", "md5", "pcre2", "pcre2-sljit", "rfc6234", "sha1",
                    "sha3_endian", "sha3_keccak", "siphash", "tinycbor", "zlib", "tlexpected", "tika-mimetypes",
                    "unicode-character-database", "unicode-cldr"),
    "Qt6Gui.dll": ("freetype", "freetype-zlib", "freetype-bdf", "freetype-pcf", "harfbuzz-ng", "libpng",
                   "emoji-segmenter", "md4c", "icc-srgb-color-profile", "d3d12memoryallocator",
                   "vulkanmemoryallocator", "vulkan-xml-spec", "rhi-miniengine-d3d12-mipmap", "opengl-headers",
                   "opengl-es2-headers", "grayraster", "smooth-scaling-algorithm", "xserverhelper", "aglfn", "xsvg",
                   "webgradients"),
    "Qt6Widgets.dll": (),
    "Qt6Network.dll": ("psl-data", "libpsl"),
    "Qt6Svg.dll": (),
    "opengl32sw.dll": ("mesa-llvmpipe", "llvm"),
    "plugins/platforms/qwindows.dll": ("wintab",),
    "plugins/platforms/qdirect2d.dll": ("wintab",),
    "plugins/platforms/qminimal.dll": (),
    "plugins/platforms/qoffscreen.dll": (),
    "plugins/styles/qmodernwindowsstyle.dll": (),
    "plugins/imageformats/qgif.dll": (),
    "plugins/imageformats/qicns.dll": (),
    "plugins/imageformats/qico.dll": (),
    "plugins/imageformats/qjpeg.dll": ("libjpeg",),
    "plugins/imageformats/qsvg.dll": (),
    "plugins/imageformats/qtga.dll": (),
    "plugins/imageformats/qtiff.dll": ("libtiff", "libjpeg"),
    "plugins/imageformats/qwbmp.dll": (),
    "plugins/imageformats/qwebp.dll": ("libwebp",),
    "plugins/iconengines/qsvgicon.dll": (),
    "plugins/generic/qtuiotouchplugin.dll": (),
    "plugins/networkinformation/qnetworklistmanager.dll": (),
    "plugins/tls/qcertonlybackend.dll": (),
    "plugins/tls/qopensslbackend.dll": (),
    "plugins/tls/qschannelbackend.dll": (),
}

# 「字串」= 在 PySide6 6.12.0 的 DLL 裡找到該元件特有的字串；「執行」= 在 PySide6 裡實際呼叫得到該功能
_CORE = "QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附"
_GUI = "QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附"
DECISIONS = {
    "blake2": (INCLUDED, _CORE + "（QCryptographicHash）"),
    "doubleconversion": (INCLUDED, _CORE + "；Windows 沒有系統版可用（-system-doubleconversion 不適用）"),
    "easing": (INCLUDED, _CORE + "（QEasingCurve）"),
    "md4": (INCLUDED, _CORE + "（QCryptographicHash）"),
    "md5": (INCLUDED, _CORE + "（QCryptographicHash）"),
    "pcre2": (INCLUDED, _CORE + "（QRegularExpression）；字串：Qt6Core.dll 有 PCRE2 的錯誤訊息"),
    "pcre2-sljit": (UNCONFIRMED, _CORE + "；JIT 是否在 Windows x64 官方套件編入無法從二進位檔確認"),
    "rfc6234": (INCLUDED, _CORE + "（QCryptographicHash、QMessageAuthenticationCode）"),
    "sha1": (INCLUDED, _CORE + "（QCryptographicHash）"),
    "sha3_endian": (INCLUDED, _CORE + "（QCryptographicHash）"),
    "sha3_keccak": (INCLUDED, _CORE + "（QCryptographicHash）"),
    "siphash": (INCLUDED, _CORE + "（QHash）"),
    "tinycbor": (INCLUDED, "QtUsage：QCborStreamReader／QCborStreamWriter，在 Qt6Core.dll"),
    "zlib": (INCLUDED, _CORE + "；Windows 沒有系統 zlib；字串：Qt6Core.dll 有 zlib 1.3.2 的錯誤訊息"),
    "tlexpected": (INCLUDED, "QtUsage：所有 Qt 模組可用的私有型別（只有標頭檔）"),
    "tika-mimetypes": (INCLUDED, "Windows 沒有 shared-mime-info，Qt Core 內嵌這份定義；字串：Qt6Core.dll 有 tika"),
    "unicode-character-database": (INCLUDED, "QtUsage：Qt Core 的字元與字串處理"),
    "unicode-cldr": (INCLUDED, _CORE + "（QTimeZone、QLocale）"),
    "freetype": (INCLUDED, "官方 Windows 套件用 Qt 內附的 FreeType；字串：Qt6Gui.dll 有 FreeType font engine 與各字型驅動名稱"),
    "freetype-zlib": (UNCONFIRMED, "FreeType 的 gzip 模組（src/gzip）；無法從二進位檔確認是否編入"),
    "freetype-bdf": (INCLUDED, "FreeType 的 BDF 驅動；字串：Qt6Gui.dll 的字型驅動表有 bdf"),
    "freetype-pcf": (INCLUDED, "FreeType 的 PCF 驅動；字串：Qt6Gui.dll 的字型驅動表有 pcf"),
    "harfbuzz-ng": (INCLUDED, _GUI + "；官方 Windows 套件用 Qt 內附的 HarfBuzz；字串：Qt6Gui.dll 有 harfbuzz"),
    "libpng": (INCLUDED, "PNG 讀寫編在 Qt6Gui.dll（QtUsage 寫 qpng 外掛，但 Qt 6 沒有獨立的 qpng 外掛）；字串：Qt6Gui.dll 有 1.6.58"),
    "emoji-segmenter": (INCLUDED, _GUI + "；字串：Qt6Gui.dll 有 emojisegmenter"),
    "md4c": (INCLUDED, "textmarkdownreader 功能；執行：PySide6 的 QTextDocument.setMarkdown 能解析 Markdown 標題"),
    "icc-srgb-color-profile": (INCLUDED, _GUI + "（QPdfWriter 的 PDF/A）；字串：Qt6Gui.dll 有 sRGB2014"),
    "d3d12memoryallocator": (INCLUDED, "QRhi 的 D3D12 後端（Windows）；字串：Qt6Gui.dll 有 D3D12MA"),
    "vulkanmemoryallocator": (INCLUDED, "QRhi 的 Vulkan 後端；字串：Qt6Gui.dll 有 vkCreateInstance 與 Vma"),
    "vulkan-xml-spec": (INCLUDED, "QVulkanFunctions 的原始碼由它產生，Vulkan 功能有編入（同上）"),
    "rhi-miniengine-d3d12-mipmap": (INCLUDED, "QRhi 的 D3D12 後端（Windows）產生 mipmap 的著色器"),
    "opengl-headers": (INCLUDED, "QtUsage：Windows 與 Linux 的 Qt GUI OpenGL 標頭"),
    "opengl-es2-headers": (INCLUDED, "QtUsage：Windows 與 Linux 的 Qt GUI OpenGL 標頭"),
    "grayraster": (INCLUDED, _GUI),
    "smooth-scaling-algorithm": (INCLUDED, _GUI + "（QImage::transformed()）"),
    "xserverhelper": (INCLUDED, _GUI + "（QRegion）"),
    "aglfn": (INCLUDED, "Qt GUI 的 PDF 產生器（QPdfWriter）"),
    "xsvg": (INCLUDED, _GUI),
    "webgradients": (INCLUDED, _GUI + "（QGradient 預設集）；字串：Qt6Gui.dll 有 WarmFlame 等名稱"),
    "psl-data": (INCLUDED, "QtUsage：Qt Network 的 QNetworkCookieJar；執行：網域 .co.uk 的 cookie 被拒、.example.co.uk 被接受"),
    "libpsl": (INCLUDED, "壓縮與查詢上面那份 Public Suffix List，同在 Qt6Network.dll"),
    "wintab": (INCLUDED, "QtUsage：Windows 平台外掛；字串：qwindows.dll、qdirect2d.dll 有 WTInfo"),
    "libjpeg": (INCLUDED, "QtUsage：qjpeg 外掛；字串：qjpeg.dll 與 qtiff.dll 有 libjpeg-turbo version 3.2.0"),
    "libtiff": (INCLUDED, "QtUsage：沒有系統 libtiff 時用在 qtiff 外掛（Windows 沒有）；字串：qtiff.dll 有 LIBTIFF"),
    "libwebp": (INCLUDED, "QtUsage：沒有系統 libwebp 時用在 qwebp 外掛（Windows 沒有）；字串：qwebp.dll 有 VP8L"),
    "android-native-style": (EXCLUDED, "只用在 Android 平台外掛"),
    "android-gradle-wrapper": (EXCLUDED, "Android 打包工具"),
    "forkfd": (EXCLUDED, "只用在 Unix"),
    "pixman": (EXCLUDED, "只用在 ARM NEON；隨附的是 x86-64"),
    "sqlite": (EXCLUDED, "Qt SQL 的 SQLite 外掛沒有隨附（QtSql 被排除）"),
    "dejayvu": (EXCLUDED, "只用在 WebAssembly 平台"),
    "xcb-xinput": (EXCLUDED, "只用在 XCB（Linux）平台外掛"),
    "qeventdispatcher_cf": (EXCLUDED, "只用在 macOS"),
    "cocoa-platform-plugin": (EXCLUDED, "macOS 平台外掛"),
    "libdbus-1-headers": (EXCLUDED, "Qt D-Bus 模組（Qt6DBus.dll）沒有隨附"),
}
# 依 qt_attribution.json 所在資料夾整批判斷
DIR_DECISIONS = {
    "qtbase/src/3rdparty/wayland/": (EXCLUDED, "Wayland 平台外掛與 Wayland Compositor，Windows 不用"),
    "qtbase/src/testlib/": (EXCLUDED, "Qt Test 模組沒有隨附"),
    "qtbase/src/testinternal/": (EXCLUDED, "只用在 Qt 自己的測試"),
    "qtbase/cmake/": (EXCLUDED, "只用在建置系統"),
    "qtbase/tests/": (EXCLUDED, "Qt 自己的測試資料"),
}
# opengl32sw.dll：Qt 文件 https://doc.qt.io/qt-6/qt-attribution-llvmpipe.html 列為 MIT 與 BSL-1.0。
# 檔案裡有 "LLVM 3.6.2"（llvmpipe 用 LLVM 即時編譯著色器），所以也附 LLVM 的授權；Qt 的文件沒有為 opengl32sw.dll 列 LLVM。
_MESA = f"https://gitlab.freedesktop.org/mesa/mesa/-/raw/mesa-{MESA}/"
_LLVM = f"https://raw.githubusercontent.com/llvm/llvm-project/llvmorg-{LLVM}/llvm/"
EXTRAS = [
    {"Id": "mesa-llvmpipe", "Name": "Mesa llvmpipe", "Version": MESA,
     "QtUsage": "Qt 官方 Windows 套件附的軟體 OpenGL（opengl32sw.dll），沒有可用的 OpenGL 2 驅動時才載入。"
                "見 https://doc.qt.io/qt-6/windows-graphics.html 與 https://doc.qt.io/qt-6/qt-attribution-llvmpipe.html",
     "LicenseId": "MIT AND BSL-1.0",
     "status": (INCLUDED, f"字串：opengl32sw.dll 有 Mesa {MESA} 與 llvmpipe；Mesa 的授權說明 docs/license.html、"
                          "Qt 文件列出的 Khronos 與 C11 threads 授權、llvmpipe 原始檔的授權"),
     "files": [(_MESA + "docs/license.html", "license.html", False),
               (_MESA + "include/GL/glext.h", "glext.h-license.txt", True),
               (_MESA + "include/c11/threads.h", "c11-threads.h-license.txt", True),
               (_MESA + "src/gallium/drivers/llvmpipe/lp_screen.c", "llvmpipe-lp_screen.c-license.txt", True)]},
    {"Id": "llvm", "Name": "LLVM", "Version": LLVM,
     "QtUsage": "靜態連結在 opengl32sw.dll 裡，供 llvmpipe 即時編譯著色器。",
     "LicenseId": "NCSA",
     "status": (INCLUDED, f"字串：opengl32sw.dll 有 LLVM {LLVM}。COPYRIGHT.regex（LLVM Support 的 regex）是否被連結進去無法確認，一併附上"),
     "files": [(_LLVM + "LICENSE.TXT", "LICENSE.TXT", False),
               (_LLVM + "lib/Support/COPYRIGHT.regex", "COPYRIGHT.regex", False)]},
]

OPENSSL_NOTE = ("OpenSSL：qopensslbackend.dll 只在執行時找 libssl-3-x64.dll／libcrypto-3-x64.dll。"
                "建置時 PyInstaller 會把建置機 PATH 上找到的這兩個檔一起收進來，packaging/assistant.spec 把它們排除，"
                "build_assistant.py 的內容掃描在它們出現時失敗，所以安裝包裡沒有給 Qt 用的 OpenSSL"
                "（Qt 另有 Windows 內建 Schannel 的後端 qschannelbackend.dll），不需要為 Qt 附 OpenSSL 的聲明。"
                "Python 自己的 libssl-3.dll／libcrypto-3.dll 隨 Python 散布，見 licenses/Python-LICENSE.txt。")


def fetch(url, cache):
    key = cache / re.sub(r"[^A-Za-z0-9._-]+", "_", url) if cache else None
    if key and key.exists():
        return key.read_bytes()
    headers = {"User-Agent": "qt-notice-collector"}
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        data = r.read()
    if key:
        key.write_bytes(data)
    return data


def first_comment(data):
    """原始檔裡第一段 /* ... */ 註解（授權所在）的原始位元組，不改一個字。"""
    start = data.index(b"/*")
    return data[start:data.index(b"*/", start) + 2] + b"\n"


def as_list(v):
    return [] if v is None else [v] if isinstance(v, str) else list(v)


def spdx_tokens(expr):
    return [t for t in re.split(r"[\s()]+", expr) if t and t not in ("AND", "OR", "WITH")]


def decide(entry):
    if entry["Id"] in DECISIONS:
        return DECISIONS[entry["Id"]]
    return next((d for p, d in DIR_DECISIONS.items() if entry["_dir"].startswith(p)), None)


def attributions(cache):
    """三個 repo 在 TAG 的所有 qt_attribution.json 項目，加上 _repo、_dir（相對 repo 根目錄）。"""
    entries = []
    for repo in REPOS:
        tree = json.loads(fetch(f"https://api.github.com/repos/qt/{repo}/" + f"git/trees/{TAG}?recursive=1", cache))
        if tree.get("truncated"):
            sys.exit(f"{repo} 的檔案樹被截斷，請改用本機 clone")
        for t in tree["tree"]:
            if t["path"].endswith("qt_attribution.json"):
                data = json.loads(fetch(raw(repo, t["path"]), cache), strict=False)  # Qt 的檔案有未跳脫的換行
                for e in (data if isinstance(data, list) else [data]):
                    entries.append({**e, "_repo": repo, "_dir": f"{repo}/{t['path'].rsplit('/', 1)[0]}/"})
    return entries


def raw(repo, path):
    return f"https://raw.githubusercontent.com/qt/{repo}/{TAG}/{path}"


def licence_sources(e):
    """[(url, 存檔名)]：LicenseFile(s) 相對於 json 所在資料夾；沒寫就用 repo 的 LICENSES/<SPDX>.txt。"""
    base = e["_dir"].split("/", 1)[1]
    files = as_list(e.get("LicenseFile")) + as_list(e.get("LicenseFiles"))
    if files:
        return [(raw(e["_repo"], os.path.normpath(base + f).replace("\\", "/")), Path(f).name) for f in files]
    return [(raw(e["_repo"], f"LICENSES/{t}.txt"), f"{t}.txt") for t in spdx_tokens(e["LicenseId"])]


def copyright_lines(texts):
    """EXTRAS 沒有 attribution 的 Copyright 欄位：取授權檔裡以 Copyright 開頭的行，只去掉行首的註解符號；
    只有年份的行（權利人寫在下一行）接上下一行。"""
    lines = [re.sub(r"^[\s/*#]*", "", ln).rstrip() for t in texts for ln in t.decode("utf-8", "replace").splitlines()]
    found = [ln + (" " + lines[i + 1] if re.fullmatch(r".*Copyright \(c\) [\d, -]+", ln, re.I) else "")
             for i, ln in enumerate(lines) if re.match(r"(\(C\) )?Copyright\b", ln, re.I)]
    return list(dict.fromkeys(found))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path)
    cache = ap.parse_args(argv).cache
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    entries = attributions(cache)
    unknown = [f"{e['Id']}（{e['_dir']}）：{e.get('QtUsage')}" for e in entries if decide(e) is None]
    if unknown:
        sys.exit("這些元件還沒判斷是否收錄，請補進 DECISIONS：\n" + "\n".join(unknown))
    ids = {e["Id"] for e in entries} | {x["Id"] for x in EXTRAS}
    if stale := (set(DECISIONS) - ids) | {i for v in QT_BINARIES.values() for i in v if i not in ids}:
        sys.exit(f"DECISIONS／QT_BINARIES 有這版 Qt 沒有的元件：{sorted(stale)}")

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    (OUT / ".gitattributes").write_text("* -text\n", encoding="utf-8", newline="\n")  # 授權檔保持下載時的原始位元組（不轉行尾）
    components, excluded = [], []
    for e in entries + EXTRAS:
        status, reason = e.get("status") or decide(e)
        if status == EXCLUDED:
            excluded.append({"id": e["Id"], "name": e["Name"], "where": e["_dir"], "usage": e.get("QtUsage"), "reason": reason})
            continue
        extra = "files" in e
        sources = e["files"] if extra else [(url, name, False) for url, name in licence_sources(e)]
        files, texts = [], []
        for url, name, cut in sources:
            data = fetch(url, cache)
            data = first_comment(data) if cut else data
            (OUT / e["Id"]).mkdir(exist_ok=True)
            (OUT / e["Id"] / name).write_bytes(data)
            texts.append(data)
            files.append({"path": f"{e['Id']}/{name}", "source": url + ("（第一段註解）" if cut else ""),
                          "sha256": hashlib.sha256(data).hexdigest()})
        components.append({
            "id": e["Id"], "name": e["Name"], "version": e.get("Version"), "usage": e.get("QtUsage"),
            "license_id": e["LicenseId"], "license": e.get("License"), "status": status, "reason": reason,
            "copyright": copyright_lines(texts) if extra else as_list(e.get("Copyright")),
            "binaries": [b for b, v in QT_BINARIES.items() if e["Id"] in v], "files": files})
    if orphan := [c["id"] for c in components if not c["binaries"]]:
        sys.exit(f"收錄的元件沒有對應到任何隨附的 Qt 檔，請補進 QT_BINARIES：{orphan}")
    manifest = {"qt_version": QT_VERSION, "tag": TAG, "repos": [f"https://github.com/qt/{r}" for r in REPOS],
                "binaries": {b: list(v) for b, v in QT_BINARIES.items()}, "components": components,
                "excluded": excluded, "openssl": OPENSSL_NOTE}
    (OUT / "components.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                         newline="\n")
    (OUT / "NOTICE.md").write_text(render(manifest), encoding="utf-8", newline="\n")
    print(f"{len(components)} 個收錄、{len(excluded)} 個不適用 → {OUT}")


def render(m):
    out = [f"# Qt {m['qt_version']} 內含的第三方元件授權聲明", "",
           "本檔由 `packaging/collect_qt_notices.py` 從 Qt 官方原始碼（" + "、".join(m["repos"]) + f"，tag `{m['tag']}`）"
           "的 `qt_attribution.json` 產生，請勿手改。授權全文在同資料夾、以元件 Id 命名的子資料夾，是原始檔的原樣內容。",
           "", "收錄與否是依 Qt 的 QtUsage 說明、官方 Windows 套件的建置方式與對隨附 DLL 的檢查所做的判斷（理由見各元件），"
           "不是 Qt 公司的聲明。「" + UNCONFIRMED + "」表示無法確認是否編入，為了不漏列仍附上。", "",
           "## 收錄的元件", ""]
    for c in m["components"]:
        out += [f"### {c['name']}（{c['id']}）", "",
                f"- 版本：{c['version'] or '（attribution 沒寫）'}",
                f"- 用途（QtUsage）：{' '.join((c['usage'] or '').split())}",
                f"- 所在檔案：{'、'.join(c['binaries'])}",
                f"- 授權：{c['license_id']}" + (f"（{c['license']}）" if c["license"] else ""),
                f"- 授權全文：{'、'.join('`' + f['path'] + '`' for f in c['files'])}",
                f"- {c['status']}：{c['reason']}", "", "```", *c["copyright"], "```", ""]
    out += ["## 不適用的元件（不在隨附的 Qt 檔案裡）", "", "| Id | 名稱 | 理由 |", "|---|---|---|"]
    out += [f"| {x['id']} | {x['name']} | {x['reason']} |" for x in m["excluded"]]
    out += ["", "## 隨附的 Qt 檔案與它們內含的元件", ""]
    out += [f"- `{b}`：{'、'.join(v) or '沒有 attribution 列出的第三方元件'}" for b, v in m["binaries"].items()]
    out += ["", "## OpenSSL", "", m["openssl"], ""]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
