"""Character-to-Spine Assistant 的 PySide6 介面：只做版面、訊號與背景執行緒，運算一律交給 service／agent（介面見 API.md）。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, Signal

from . import agent, service

AUTO_SYNC_MS = 1500  # 自動同步：停手這麼久才套用
OK = {"ok", "PASS", "unchanged"}
ANIM_LABELS = {"idle": "Idle", "happy": "Happy", "walk": "Walk", "shake": "Shake"}
AGENT_NAMES = {"claude": "Claude Code", "codex": "Codex"}
CLOUD = {"claude": "Anthropic", "codex": "OpenAI"}
STAGE_ACTIONS = [("analyze", "自動拆圖"), ("prepare", "自動補圖"), ("rig", "建立骨架"),
                 ("animate", "建立基礎動畫"), ("validate", "品質檢查")]
ESSENTIAL = {"Python", "套件", "Java", "Skeleton Viewer", "輸出位置"}  # 缺了就無法生成或預覽；其餘（GPU、Spine 編輯器）可選
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
# service 在每個階段開始前檢查 cancelled：取消後目前階段跑完就停，專案回到操作前
CANCELLABLE = {"animate", "part", "prompt", "agent-generate", "generate", "reanalyze"}
CANCEL_TIP = "目前的步驟做完就停下，專案回到操作前，Viewer 保留上一版。"
KIND_TEXT = {"viewer": "開啟 Skeleton Viewer", "check": "品質檢查", "restore": "版本還原", "export": "匯出角色資產",
             "part": "局部補圖", "animate": "套用參數並同步", "generate": "一鍵生成", "agent-generate": "AI 分析並生成",
             "reanalyze": "重新解析", "prompt": "需求轉參數", "install": "下載並安裝"}
# 進度區給美術看的階段名稱（service 的 progress stage → 白話）；工作種類的名稱用於還沒有階段回報時
STAGE_PLAIN = {"analyze": "正在分析角色", "agent": "正在分析角色", "prepare": "正在處理部件", "rig": "正在更新動畫",
               "animate": "正在更新動畫", "expose": "正在修復細節", "refine": "正在修復細節", "export": "正在同步預覽",
               "viewer": "正在同步預覽", "validate": "正在檢查畫面", "check": "正在檢查畫面", "done": "即將完成"}
KIND_PLAIN = {"viewer": "正在開啟預覽", "check": "正在檢查畫面", "restore": "正在還原版本", "export": "正在匯出",
              "part": "正在處理部件", "animate": "正在更新動畫", "generate": "正在分析角色", "agent-generate": "正在分析角色",
              "reanalyze": "正在分析角色", "prompt": "正在理解需求"}
PARAM_STATE = {"pending": ("尚未套用", "#ffb74d"), "processing": ("處理中", "#c9d1de"), "applied": ("已套用", "#8fd18f"),
               "failed": ("失敗", "#ff8a80"), "cancelled": ("已取消", "#9a9a9a")}
MESH_DEFAULTS = {"enabled": False, "target": 2000, "mode": "adaptive", "per_part": {}}  # mesh.configure 的參數與預設
REPAIR_SOURCES = {"local": "本機", "manual": "人工替換"}
# 還沒做好的功能：一律停用（灰色），滑鼠移上去說明預計做什麼。Qt 停用的控制項仍會顯示提示；
# 依狀態開關按鈕的程式不碰這些控制項，只在建好畫面時鎖一次。
LOCKED = {
    "btnPart": "尚未開放。預計功能：選一個部件，交給 Codex 產圖補上被遮住的地方，本機對位後換上。",
    "btnRepair": "尚未開放。預計功能：只重新補這個部件被遮住的地方，其他部件不變。",
    "btnRestore": "尚未開放。預計功能：Viewer、動畫參數與網格回到上一個發佈版本。",
    "btnMeshRestore": "尚未開放。預計功能：網格設定回到上一個發佈版本。",
    "comboSource": "尚未開放。預計功能：選「人工替換」，用自己修好的 PNG 取代部件，看過前後比較再套用。",
}
MODEL_DEFAULT = "預設（由該 AI 決定）"  # AI 設定的模型清單第一項：不指定模型（空字串）
LAYOUT_VERSION = 1  # 分隔條的組成改變時遞增：舊的位置不再套用，改用預設版面
STATUS_TEXT = {"ok": "成功", "PASS": "成功", "unchanged": "成功（沒有變更）", "FAIL": "失敗", "BLOCKED": "無法執行",
               "needs_input": "需要補資料", "cancelled": "已取消", "warning": "完成，但有提醒"}
QUALITY_TEXT = {"FAIL": "待優化", "BLOCKED": "待處理"}  # 品質檢查找到要改善的地方：不是程式失敗
WARN = "#ffb74d"  # 提醒色（尚未套用、有待優化）；錯誤紅只給真正的失敗


def _findings(result, kind):
    """品質檢查跑完並找到要改善的地方（檢查本身當掉時沒有 checks，照失敗處理）。"""
    return kind == "check" and "checks" in result and result.get("status") in QUALITY_TEXT


QSS = """
* { color: #e6e6e6; }
QMainWindow, QDialog, QWidget#central { background: #1f1f1f; }
QFrame#panel { background: #262626; border: 1px solid #3a3a3a; border-radius: 10px; }
QLabel#title { font-size: 13pt; font-weight: 600; }
QLabel#section { font-weight: 600; color: #d6d6d6; }
QLabel#hint, QLabel#muted { color: #9a9a9a; }
QLabel#labelError { color: #ff8a80; }
QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox {
  background: #262626; border: 1px solid #3a3a3a; border-radius: 6px; padding: 5px 10px; }
QPushButton:hover, QToolButton:hover, QComboBox:hover, QSpinBox:hover { border-color: #5a6b85; }
QPushButton:disabled, QToolButton:disabled, QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: #6a6a6a; border-color: #303030; }
QCheckBox:disabled { color: #6a6a6a; }
QPushButton#btnGenerate { background: #2f3d52; border: 1px solid #3f5170; font-size: 11pt; font-weight: 600; padding: 10px; }
QPushButton#btnGenerate:hover { background: #374863; }
QPushButton#btnGenerate:disabled { background: #283039; color: #7d8794; }
QToolButton:checked { background: #2f3d52; border-color: #5a6b85; }
QToolButton:checked:disabled { background: #2f3d52; color: #c9d1de; border-color: #3f5170; }
QComboBox QAbstractItemView { background: #262626; border: 1px solid #3a3a3a; selection-background-color: #2f3d52; }
QListWidget, QPlainTextEdit, QTreeWidget { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 6px; }
QListWidget::item:selected, QTreeWidget::item:selected { background: #2f3d52; }
QHeaderView::section { background: #262626; border: none; border-bottom: 1px solid #3a3a3a; padding: 4px; }
QSlider::groove:horizontal { height: 4px; background: #3a3a3a; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #6b7a93; border-radius: 2px; }
QSlider::handle:horizontal { background: #c9d1de; width: 14px; margin: -6px 0; border-radius: 7px; }
QProgressBar { background: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 4px; text-align: center; }
QProgressBar::chunk { background: #4a5d7c; border-radius: 3px; }
QScrollArea, QScrollArea > QWidget > QWidget { border: none; background: transparent; }
QSplitter::handle { background: #1f1f1f; }
QStatusBar { color: #b0b0b0; }
QToolTip { background: #2b2b2b; color: #e6e6e6; border: 1px solid #3a3a3a; }
"""


def _ok(result):
    return result.get("status") in OK


def _label(text, name=None, wrap=False):
    lab = QtWidgets.QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _panel(layout_cls=QtWidgets.QVBoxLayout):
    frame = QtWidgets.QFrame(objectName="panel")
    lay = layout_cls(frame)
    lay.setContentsMargins(12, 10, 12, 10)
    return frame, lay


def _cap(key):
    return key[:1].upper() + key[1:]


class ElidedLabel(QtWidgets.QLabel):
    """長檔名以中間省略顯示；完整路徑放在 tooltip。"""

    def __init__(self, name):
        super().__init__(objectName=name)
        self._full = ""
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(60)

    def set_full(self, text, tip):
        self._full = text
        self.setToolTip(tip)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideMiddle, max(self.width(), 40)))


def _checker():
    tile = QtGui.QPixmap(16, 16)
    tile.fill(QtGui.QColor("#cfcfcf"))
    p = QtGui.QPainter(tile)
    p.fillRect(0, 0, 8, 8, QtGui.QColor("#9a9a9a"))
    p.fillRect(8, 8, 8, 8, QtGui.QColor("#9a9a9a"))
    p.end()
    return QtGui.QBrush(tile)


BACKGROUNDS = {"dark": "深灰底", "white": "白底", "checker": "棋盤格"}
ZOOMS = {0: "符合視窗", 1: "100%", 2: "200%", 4: "400%", 8: "800%"}


def _qimage(img):
    """PIL RGBA → QImage（None 照傳）。"""
    if img is None:
        return None
    return QtGui.QImage(img.tobytes("raw", "RGBA"), img.width, img.height, img.width * 4, QtGui.QImage.Format_RGBA8888).copy()


class PreviewLabel(QtWidgets.QLabel):
    """圖片預覽（QImage 或檔案路徑）：背景（深灰／白／棋盤格）、縮放（符合視窗或倍率）、以原圖像素標出的問題位置框。"""

    def __init__(self, name="labelPreview"):
        super().__init__(objectName=name)
        self._pix = QtGui.QPixmap()
        self.bg, self.zoom, self.boxes, self.lines = "dark", 0, [], []
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(140, 140)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        self.setStyleSheet("background:#151515; border-radius:8px; color:#8a8a8a;")

    def set_image(self, image, empty_text, boxes=(), lines=()):
        if isinstance(image, QtGui.QImage):
            self._pix = QtGui.QPixmap.fromImage(image)
        else:
            self._pix = QtGui.QPixmap(str(image)) if image else QtGui.QPixmap()
        self.boxes = [b for b in boxes if b and len(b) == 4]
        self.lines = list(lines)  # 網格線：[((x1, y1), (x2, y2))]，圖片像素座標
        if self._pix.isNull():
            self.clear()
            self.setMinimumSize(140, 140)
            self.setText(empty_text)
        self._fit()

    def set_view(self, bg=None, zoom=None):
        self.bg = self.bg if bg is None else bg
        self.zoom = self.zoom if zoom is None else zoom
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        if self._pix.isNull():
            return
        if self.zoom:
            size = self._pix.size() * self.zoom
            self.setMinimumSize(size)  # 放大時由外層捲動區捲動
        else:
            self.setMinimumSize(140, 140)
            size = self._pix.size().scaled(self.size() - QtCore.QSize(16, 16), Qt.KeepAspectRatio)
        if size.isEmpty():
            return
        canvas = QtGui.QPixmap(size)
        p = QtGui.QPainter(canvas)
        p.fillRect(canvas.rect(), {"white": QtGui.QBrush(Qt.white), "checker": _checker()}.get(self.bg, QtGui.QColor("#3a3a3a")))
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, not self.zoom)  # 放大檢視看得到單一像素
        p.drawPixmap(canvas.rect(), self._pix)
        k = size.width() / self._pix.width()
        p.setPen(QtGui.QPen(QtGui.QColor(0, 229, 255, 170), 1))
        p.drawLines([QtCore.QLineF(x1 * k, y1 * k, x2 * k, y2 * k) for (x1, y1), (x2, y2) in self.lines])
        p.setPen(QtGui.QPen(QtGui.QColor("#ff3d71"), 2))
        for x, y, w, h in self.boxes:
            p.drawRect(QtCore.QRectF(x * k, y * k, max(w * k, 3), max(h * k, 3)))
        p.end()
        self.setPixmap(canvas)


class Job(QtCore.QThread):
    """背景工作：fn(progress, cancelled) -> dict。取消＝設旗標，service 在下一階段開始前檢查。"""

    progressed = Signal(str, float, str, bool)
    done = Signal(dict)

    def __init__(self, kind, fn, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.fn = fn
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def cancelled(self):
        return self._cancel

    def _progress(self, stage, fraction=None, message="", *extra, reused=False, **_):
        """reused＝這個階段沿用既有結果（關鍵字或附帶的 dict；沒給當作 False）。"""
        reused = bool(reused) or any(isinstance(e, dict) and e.get("reused") for e in extra)
        self.progressed.emit(str(stage), -1.0 if fraction is None else float(fraction), str(message or ""), reused)

    def run(self):
        text = KIND_TEXT.get(self.kind)
        if text:  # 每個工作至少回報開始與結束，進度區不會是空的
            self._progress(self.kind, None, f"{text}：開始")
        try:
            result = self.fn(self._progress, self.cancelled) or {}
        except Exception:  # noqa: BLE001 — service 不丟例外；這裡只防 UI 自己組的流程出錯時介面卡死
            result = {"status": "FAIL", "message": service.UNEXPECTED, "next": service.UNEXPECTED_NEXT,
                      "detail": traceback.format_exc()}
        if text:
            self._progress("done", 1.0, f"{text}：結束")
        self.done.emit(dict(result))


def _recent_workdirs():
    """最近專案的工作目錄清單。設定檔是外部資料：壞掉、缺欄位或路徑已不存在的項目一律略過，不讓視窗開不起來。"""
    try:
        entries = service.recent()
    except Exception:  # noqa: BLE001 — 設定檔損毀時當作沒有最近專案
        return []
    out = []
    for entry in entries if isinstance(entries, list) else []:
        wd = entry.get("workdir") if isinstance(entry, dict) else None
        if isinstance(wd, str) and wd and Path(wd).is_dir():
            out.append(wd)
    return out


def _usable(found, provider="auto"):
    """這個 Provider 設定下可以用的 Agent（依嘗試順序）：指定的只看它自己，自動選擇依序列出所有可用的。"""
    names = agent.AGENTS if provider == "auto" else [provider]
    return [k for k in names if (found or {}).get(k, {}).get("available")]


NO_AGENT_HELP = ("找不到可用的 Claude Code 或 Codex。請先安裝並登入 Claude Code（或 Codex），再到「AI 設定」按「重新檢查」。"
                 "已有部件設定的專案不需要 AI，所有功能照常可用。")


class EnvDialog(QtWidgets.QDialog):
    """環境設定：service.environment() 各項狀態、Viewer／Java 下載安裝或指定既有檔案、Agent 偵測結果與登入說明。"""

    def __init__(self, parent=None, found=None):
        super().__init__(parent, objectName="envDialog")
        self.setWindowTitle("環境設定")
        self.setMinimumSize(760, 520)
        self._job = None
        self._found = found
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_label("環境檢查", "section"))
        self.tree = QtWidgets.QTreeWidget(objectName="treeEnv")
        self.tree.setHeaderLabels(["項目", "狀態", "說明"])
        self.tree.setRootIsDecorated(False)
        self.tree.setWordWrap(True)
        lay.addWidget(self.tree, 1)
        lay.addWidget(_label("本機 Agent（為新圖片分析部件、把文字需求換成參數）", "section"))
        self.labelAgent = _label("", "labelAgent", wrap=True)
        self.labelAgent.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.labelAgent)
        row = QtWidgets.QHBoxLayout()
        self.btnInstall = QtWidgets.QPushButton("下載並安裝 Viewer／Java", objectName="btnInstallViewer")
        self.btnJava = QtWidgets.QPushButton("指定既有 Java…", objectName="btnPickJava")
        self.btnViewerJar = QtWidgets.QPushButton("指定既有 Viewer…", objectName="btnPickViewer")
        self.btnCancelInstall = QtWidgets.QPushButton("取消下載", objectName="btnCancelInstall")
        self.btnRefresh = QtWidgets.QPushButton("重新檢查", objectName="btnRefreshEnv")
        for b in (self.btnInstall, self.btnJava, self.btnViewerJar, self.btnCancelInstall, self.btnRefresh):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.progress = QtWidgets.QProgressBar(objectName="progressInstall")
        self.progress.setRange(0, 100)
        self.progress.hide()
        self.labelInstall = _label("", "labelInstall", wrap=True)
        lay.addWidget(self.progress)
        lay.addWidget(self.labelInstall)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        box.button(QtWidgets.QDialogButtonBox.Close).setText("關閉")
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self.btnCancelInstall.hide()
        self.btnInstall.clicked.connect(self.install)
        self.btnJava.clicked.connect(lambda: self.pick("java"))
        self.btnViewerJar.clicked.connect(lambda: self.pick("viewer_jar"))
        self.btnCancelInstall.clicked.connect(lambda: self._job and self._job.cancel())
        self.btnRefresh.clicked.connect(lambda: self.refresh(redetect=True))
        self.refresh(redetect=found is None)

    def refresh(self, redetect=False):
        self.tree.clear()
        missing_tools = False
        for item in _environment():
            ok = item.get("status") == "PASS"
            missing_tools |= (not ok and item.get("name") in ("Java", "Skeleton Viewer"))
            text = service.plain(item.get("detail") or "")
            if not ok and item.get("fix"):
                text += f"\n處理方式：{item['fix']}"
            row = QtWidgets.QTreeWidgetItem([item.get("name", ""), "通過" if ok else item.get("status", "缺少"), text])
            row.setForeground(1, QtGui.QColor("#8fd18f" if ok else "#ffb74d" if item.get("status") == "BLOCKED" else "#ff8a80"))
            row.setToolTip(2, text)
            self.tree.addTopLevelItem(row)
        self.tree.resizeColumnToContents(0)
        self.tree.resizeColumnToContents(1)
        self.btnInstall.setText("下載並安裝 Viewer／Java" if missing_tools else "重新下載 Viewer／Java")
        if redetect:
            self._found = agent.detect()
        lines = [] if _usable(self._found) else [NO_AGENT_HELP]
        lines += [f"・{v.get('detail', '')}" for v in (self._found or {}).values()]
        self.labelAgent.setText("\n".join(lines + ["要選用哪個 AI、等待上限與重試次數，請到「AI 設定」。"]))

    def found(self):
        return self._found

    def pick(self, which):
        if which == "java":
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "選擇 java.exe", "", "Java (java.exe javaw.exe);;所有檔案 (*)")
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "選擇 Skeleton Viewer 3.8.99（.jar）", "", "Viewer (*.jar)")
        if path:
            result = service.set_tool_paths(**{which: path})
            self.labelInstall.setText(result.get("message", "") + (f"\n下一步：{result['next']}" if result.get("next") else ""))
            self.refresh()

    def install(self):
        self.btnInstall.setEnabled(False)
        self.btnCancelInstall.show()
        self.progress.setValue(0)
        self.progress.show()
        self._job = Job("install", lambda p, c: service.install_viewer(progress=p, cancelled=c), self)
        self._job.progressed.connect(self._on_progress)
        self._job.done.connect(self._installed)
        self._job.start()

    def _on_progress(self, stage, fraction, message, _reused=False):
        self.labelInstall.setText(message or stage)
        if fraction >= 0:
            self.progress.setValue(int(fraction * 100))

    def _installed(self, result):
        self._job.wait()
        self._job = None
        self.btnInstall.setEnabled(True)
        self.btnCancelInstall.hide()
        self.progress.hide()
        self.labelInstall.setText(result.get("message", "") + (f"\n下一步：{result['next']}" if result.get("next") else ""))
        self.refresh()

    def done(self, code):  # 下載中關閉：設取消旗標並等它停（service 只在落檔前核對雜湊，不會留半個檔）
        if self._job is not None:
            self._job.cancel()
            self._job.wait()
        super().done(code)


class ProviderDialog(QtWidgets.QDialog):
    """AI 設定：選 Provider、等待上限、重試次數、模型；顯示各 Agent 是否安裝、能否使用（各 CLI 自己的非互動檢查）。
    只存選擇，不讀也不存任何憑證。"""

    def __init__(self, parent=None, found=None):
        super().__init__(parent, objectName="providerDialog")
        self.setWindowTitle("AI 設定")
        self.setMinimumWidth(560)
        self._found = found
        s = service.provider_settings()
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.comboProvider = QtWidgets.QComboBox(objectName="comboProvider")
        for key, text in service.PROVIDERS.items():
            self.comboProvider.addItem(text, key)
        self.comboProvider.setCurrentIndex(self.comboProvider.findData(s["provider"]))
        (t_lo, t_hi), (r_lo, r_hi) = service.AI_LIMITS["timeout"], service.AI_LIMITS["retries"]
        self.spinTimeout = QtWidgets.QSpinBox(objectName="spinTimeout", minimum=t_lo, maximum=t_hi, value=s["timeout"], suffix=" 秒")
        self.spinRetries = QtWidgets.QSpinBox(objectName="spinRetries", minimum=r_lo, maximum=r_hi, value=s["retries"], suffix=" 次")
        # 模型：可從偵測到的清單選，也可自己輸入清單以外的名稱；清單隨「使用哪個 AI」切換
        self.comboModel = QtWidgets.QComboBox(objectName="comboModel", editable=True)
        self.comboModel.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.comboModel.setEditText(s["model"])
        self._models_for = s["provider"]  # 清單目前是哪個 AI 的：換 AI 時，另一家的模型名稱不帶過去
        self.comboProvider.currentIndexChanged.connect(lambda *_: self._fill_models())
        form.addRow("使用哪個 AI", self.comboProvider)
        form.addRow("等待上限", self.spinTimeout)
        form.addRow("失敗時重試", self.spinRetries)
        form.addRow("模型", self.comboModel)
        lay.addLayout(form)
        lay.addWidget(_label("選 Claude Code 或 Codex 時只用那一個，失敗也不會改用另一個；「自動選擇」才會依序嘗試，"
                             "並使用各 AI 的預設模型。圖片第一次交給 AI 前會先詢問你。", "hint", wrap=True))
        lay.addWidget(_label("各 AI 的狀態", "section"))
        self.status = {}
        for key in agent.AGENTS:
            self.status[key] = _label("", f"labelProvider_{key}", wrap=True)
            lay.addWidget(self.status[key])
        row = QtWidgets.QHBoxLayout()
        self.btnRecheck = QtWidgets.QPushButton("重新檢查", objectName="btnRecheckProvider")
        self.btnRecheck.clicked.connect(lambda: self.refresh(redetect=True))
        row.addWidget(self.btnRecheck)
        row.addStretch(1)
        lay.addLayout(row)
        self.labelSaveError = _label("", "labelError", wrap=True)
        lay.addWidget(self.labelSaveError)
        self.comboModel.editTextChanged.connect(lambda _t: self.labelSaveError.clear())
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Save).setText("儲存")
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self.refresh(redetect=found is None)

    def refresh(self, redetect=False):
        if redetect:
            self._found = agent.detect()
        for key, lab in self.status.items():
            info = (self._found or {}).get(key, {})
            lab.setText(("✔ " if info.get("available") else "✖ ") + (info.get("detail") or f"{AGENT_NAMES[key]}：尚未檢查"))
            lab.setStyleSheet(f"color:{'#8fd18f' if info.get('available') else '#ffb74d'};")
        self._fill_models()

    def _model(self):
        text = self.comboModel.currentText().strip()
        return "" if text == MODEL_DEFAULT else text

    def _fill_models(self):
        """第一項是「預設」（空字串），其後是偵測到的模型；目前的值不在清單裡也照樣留在輸入框。"""
        key, value = self.comboProvider.currentData(), self._model()
        names = [] if key == "auto" else (self._found or {}).get(key, {}).get("models") or []
        if key != self._models_for and value not in names:
            value = ""
        self._models_for = key
        self.comboModel.blockSignals(True)
        self.comboModel.clear()
        self.comboModel.addItem(MODEL_DEFAULT, "")
        for name in names:
            self.comboModel.addItem(name, name)
        i = self.comboModel.findData(value)
        self.comboModel.setCurrentIndex(max(i, 0))
        if i < 0:
            self.comboModel.setEditText(value)  # 清單外的名稱（自己輸入的或舊設定）
        self.comboModel.blockSignals(False)
        self.comboModel.setEnabled(key != "auto")
        self.comboModel.setToolTip("「自動選擇」時每個 AI 都用它自己的預設模型；要指定模型，先選 Claude Code 或 Codex"
                                   if key == "auto" else "從清單選，或直接輸入清單以外的模型名稱")

    def found(self):
        return self._found

    def accept(self):
        r = service.save_provider_settings(self.comboProvider.currentData(), self.spinTimeout.value(),
                                           self.spinRetries.value(), self._model())
        if not _ok(r):
            self.labelSaveError.setText(f"{r.get('message', '')}：{r.get('next', '')}")
            return
        super().accept()


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__(objectName="mainWindow")
        self.setWindowTitle("Character-to-Spine Assistant")
        self.setMinimumSize(1100, 720)
        self.setAcceptDrops(True)
        self.workdir = None
        self.image = None
        self.job = None
        self.agent_info = None  # detect() 的結果；None＝還在偵測
        self.ai = service.provider_settings()
        self.params = {}  # 已套用的值 {motion: {name: value}}（Viewer 目前顯示的那一版）
        self.pending = {}  # (motion, name) -> value：滑桿改了但還沒送出的值，只在記憶體
        self.inflight = {}  # (motion, name) -> value：正在套用的這一批（處理中，不算尚未套用、不能放棄）
        self.param_state = {}  # (motion, name) -> pending／processing／applied／failed／cancelled
        self.followup = False  # 自動同步：工作進行中又到時間，結束後只再跑一次（用最新的值）
        self._retry = None  # 上一個失敗工作的 (kind, fn, after)，給「重試」
        self._t0 = time.time()
        self.out_root = service.out_root()  # 新專案的輸出位置
        self.stage_poll = QtCore.QTimer(self, interval=1000)  # 一鍵生成沒有階段回呼時：每秒看哪些階段的產物已更新
        self.stage_poll.timeout.connect(self._poll_stages)
        self.tick = QtCore.QTimer(self, interval=1000)  # 進度區的已等秒數
        self.tick.timeout.connect(self._tick)
        self.hidden_parts = set()
        self.defects = []  # 品質檢查的缺陷（quality.check 的 defects）
        self._checked = False  # 這個專案在這次開啟後跑過品質檢查
        self.candidates = {}  # 部件 -> 使用者加入的人工替換候選（只在記憶體）
        self._applied = None  # (部件, 套用前的圖層)：前後比較用
        self.debounce = QtCore.QTimer(self, singleShot=True, interval=AUTO_SYNC_MS)  # 自動同步的停手計時
        self.debounce.timeout.connect(self._auto_fire)
        self.mesh = {}  # service.mesh_status：已套用的網格設定與實際面數
        self.mesh_pending = {}  # enabled／target／mode／per_part -> 值：網格設定改了但還沒套用
        self._mesh_loading = False  # 把已套用的值放回控制項時，不算使用者修改
        self._build()
        self._restore_layout()
        self._refresh_recent()
        self._set_project(None)
        self._detect_agent()

    # ---------- 版面 ----------
    def _build(self):
        central = QtWidgets.QWidget(objectName="central")
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 6)
        root.setSpacing(8)
        self.setCentralWidget(central)
        root.addWidget(self._build_top())
        # 各區塊以分隔條隔開、可拖拉；拖不到看不見（不可收合，各區塊有最小尺寸）。內容變多的區塊在自己裡面捲動
        split = QtWidgets.QSplitter(Qt.Horizontal, objectName="splitMain")
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_left())
        split.addWidget(self._build_right())
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 5)
        self.splitRoot = QtWidgets.QSplitter(Qt.Vertical, objectName="splitRoot")
        self.splitRoot.setChildrenCollapsible(False)
        self.splitRoot.addWidget(split)
        self.splitRoot.addWidget(self._build_status())
        self.splitRoot.setStretchFactor(0, 1)  # 視窗變大時多的高度給上方工作區
        root.addWidget(self.splitRoot, 1)
        self.splits = (self.splitRoot, split, self.splitLeft)
        for name, tip in LOCKED.items():
            w = self.findChild(QtWidgets.QWidget, name)
            w.setEnabled(False)
            w.setToolTip(tip)
        self.statusBar().showMessage("拖入 PNG／JPG 角色圖片或專案資料夾即可開始")

    def _build_top(self):
        panel, lay = _panel(QtWidgets.QHBoxLayout)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.addWidget(_label("Character-to-Spine Assistant", "title"))
        lay.addSpacing(8)
        self.btnImport = QtWidgets.QPushButton("匯入角色圖片", objectName="btnImport")
        self.btnOpen = QtWidgets.QPushButton("開啟既有專案", objectName="btnOpen")
        self.comboRecent = QtWidgets.QComboBox(objectName="comboRecent")
        self.comboRecent.setMinimumContentsLength(8)
        self.comboRecent.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.btnOutput = QtWidgets.QPushButton("輸出位置…", objectName="btnOutput")
        self.btnFolder = QtWidgets.QToolButton(text="開啟資料夾", objectName="btnFolder")
        self.btnFolder.setToolTip("在檔案總管開啟目前專案的交付資料夾（還沒產生時開啟專案資料夾）")
        self.btnEnv = QtWidgets.QPushButton("環境設定", objectName="btnEnv")
        self.btnProvider = QtWidgets.QPushButton("AI 設定", objectName="btnProvider")
        self.btnProvider.setToolTip("選擇用 Claude Code 或 Codex 分析新圖片，以及等待上限與重試次數")
        self._show_out_root()
        for w in (self.btnImport, self.btnOpen, self.comboRecent, self.btnOutput, self.btnFolder, self.btnEnv, self.btnProvider):
            lay.addWidget(w)
        lay.addSpacing(8)
        lay.addWidget(_label("目前專案：", "muted"))
        self.labelProject = ElidedLabel("labelProject")
        lay.addWidget(self.labelProject, 1)
        self.btnImport.clicked.connect(self._pick_image)
        self.btnOpen.clicked.connect(self._pick_project)
        self.comboRecent.activated.connect(self._open_recent)
        self.btnOutput.clicked.connect(self._pick_out_root)
        self.btnFolder.clicked.connect(self._open_output)
        self.btnEnv.clicked.connect(self.open_env)
        self.btnProvider.clicked.connect(self.open_provider)
        return panel

    def _build_left(self):
        panel, lay = _panel()
        head = QtWidgets.QHBoxLayout()
        head.addWidget(_label("角色預覽", "section"))
        head.addStretch(1)
        self.btnShowSource = QtWidgets.QToolButton(text="原圖", objectName="btnShowSource", checkable=True, checked=True)
        self.btnShowLayers = QtWidgets.QToolButton(text="合成", objectName="btnShowLayers", checkable=True)
        self.btnShowPart = QtWidgets.QToolButton(text="單一部件", objectName="btnShowPart", checkable=True)
        self.btnShowPart.setToolTip("只顯示部件清單選取的那一個部件")
        group = QtWidgets.QButtonGroup(panel)
        for b in (self.btnShowSource, self.btnShowLayers, self.btnShowPart):
            group.addButton(b)
            head.addWidget(b)
            b.toggled.connect(lambda on: on and self._refresh_preview())
        lay.addLayout(head)
        view = QtWidgets.QHBoxLayout()
        self.comboZoom = QtWidgets.QComboBox(objectName="comboZoom")
        self.comboBg = QtWidgets.QComboBox(objectName="comboBg")
        for combo, items in ((self.comboZoom, ZOOMS), (self.comboBg, BACKGROUNDS)):
            for key, text in items.items():
                combo.addItem(text, key)
        self.comboZoom.currentIndexChanged.connect(lambda *_: self.preview.set_view(zoom=self.comboZoom.currentData()))
        self.comboBg.currentIndexChanged.connect(lambda *_: self.preview.set_view(bg=self.comboBg.currentData()))
        view.addWidget(_label("縮放", "muted"))
        view.addWidget(self.comboZoom)
        view.addWidget(_label("背景", "muted"))
        view.addWidget(self.comboBg)
        view.addStretch(1)
        lay.addLayout(view)
        self.preview = PreviewLabel()
        self.scrollPreview = QtWidgets.QScrollArea(objectName="scrollPreview", widgetResizable=True)
        self.scrollPreview.setWidget(self.preview)
        self.scrollPreview.setMinimumHeight(120)
        self.splitLeft = QtWidgets.QSplitter(Qt.Vertical, objectName="splitLeft")  # 預覽｜部件清單
        self.splitLeft.setChildrenCollapsible(False)
        top, bottom = QtWidgets.QWidget(), QtWidgets.QWidget()
        top_lay, bottom_lay = QtWidgets.QVBoxLayout(top), QtWidgets.QVBoxLayout(bottom)
        top_lay.setContentsMargins(0, 0, 0, 0)
        bottom_lay.setContentsMargins(0, 0, 0, 0)
        top_lay.addWidget(self.scrollPreview, 1)
        top_lay.addWidget(_label("素材預覽；實際動畫在 Skeleton Viewer 播放。紅框＝品質檢查找到問題的位置", "hint", wrap=True))
        bottom_lay.addWidget(_label("部件（取消勾選＝在預覽中隱藏；選取＝標示該部件；⚠＝待優化，選取後看建議）", "section", wrap=True))
        self.listParts = QtWidgets.QListWidget(objectName="listParts")
        self.listParts.setMinimumHeight(60)
        self.listParts.currentItemChanged.connect(lambda *_: self._on_part_selected())
        self.listParts.itemChanged.connect(self._on_part_toggled)
        bottom_lay.addWidget(self.listParts, 1)
        self.splitLeft.addWidget(top)
        self.splitLeft.addWidget(bottom)
        self.splitLeft.setStretchFactor(0, 2)
        self.splitLeft.setStretchFactor(1, 1)
        lay.addWidget(self.splitLeft, 1)
        return panel

    def _build_right(self):
        scroll = QtWidgets.QScrollArea(objectName="scrollRight")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(8)
        col.addWidget(self._build_stages())
        col.addWidget(self._build_repair())
        col.addWidget(self._build_params())
        col.addStretch(1)
        scroll.setWidget(inner)
        right = QtWidgets.QWidget()  # 操作按鈕固定在捲動區下方：150% 縮放時一鍵生成也不會被捲出畫面
        lay = QtWidgets.QVBoxLayout(right)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(scroll, 1)
        lay.addWidget(self._build_actions())
        right.setMinimumWidth(520)
        return right

    def _build_stages(self):
        panel, lay = _panel(QtWidgets.QHBoxLayout)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(_label("自動化功能", "section"))
        grid = QtWidgets.QGridLayout()
        grid.setColumnStretch(2, 1)
        self.stage_marks, self.stage_buttons = {}, {}
        for r, (key, text) in enumerate(STAGE_ACTIONS):
            mark = _label("○", f"labelStage_{key}")
            btn = QtWidgets.QPushButton(text, objectName=f"btnStage_{key}")
            btn.clicked.connect(lambda _=False, k=key: self.run_stage(k))
            state = _label("", f"labelStageState_{key}")
            self.stage_marks[key] = (mark, state)
            self.stage_buttons[key] = btn
            grid.addWidget(mark, r, 0)
            grid.addWidget(btn, r, 1)
            grid.addWidget(state, r, 2)
        left.addLayout(grid)
        lay.addLayout(left, 3)
        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.VLine)
        sep.setStyleSheet("color:#3a3a3a;")
        lay.addWidget(sep)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(_label("動畫類型", "section"))
        flow = QtWidgets.QHBoxLayout()
        self.anim_buttons = {}
        for key, text in ANIM_LABELS.items():
            b = QtWidgets.QToolButton(text=text, objectName=f"btnAnim_{key}", checkable=True)
            self.anim_buttons[key] = b
            flow.addWidget(b)
        self.anim_buttons["idle"].setChecked(True)
        self.anim_buttons["idle"].setEnabled(False)
        self.anim_buttons["idle"].setToolTip("Idle 一律包含")
        flow.addStretch(1)
        right.addLayout(flow)
        right.addWidget(_label("可複選；Idle 一律包含。按「一鍵生成角色」套用。", "hint", wrap=True))
        right.addStretch(1)
        lay.addLayout(right, 2)
        return panel

    def _build_repair(self):
        """部件檢查與修復：選取部件的問題說明（工程資訊在收合的進階區）、重新拆圖／重新補圖、候選與前後比較。"""
        panel, lay = _panel()
        head = QtWidgets.QHBoxLayout()
        head.addWidget(_label("部件檢查與修復", "section"))
        self.labelPartName = _label("", "labelPartName")
        head.addWidget(self.labelPartName, 1)
        lay.addLayout(head)
        self.labelPartIssue = _label("先在左側部件清單選一個部件", "labelPartIssue", wrap=True)
        lay.addWidget(self.labelPartIssue)
        self.btnAdvanced = QtWidgets.QToolButton(text="進階資訊 ▸", objectName="btnAdvanced", checkable=True)
        self.btnAdvanced.toggled.connect(self._toggle_advanced)
        lay.addWidget(self.btnAdvanced)
        self.textAdvanced = QtWidgets.QPlainTextEdit(objectName="textAdvanced", readOnly=True)
        self.textAdvanced.setFixedHeight(90)
        self.textAdvanced.hide()
        lay.addWidget(self.textAdvanced)
        form = QtWidgets.QHBoxLayout()
        self.comboQuality = QtWidgets.QComboBox(objectName="comboQuality")
        for key, text in service.QUALITY_MODES.items():
            self.comboQuality.addItem(text, key)
        self.comboQuality.setToolTip("Standard：沿用現有流程；High Quality：以完整部件輪廓做純度檢查，較慢")
        self.comboSource = QtWidgets.QComboBox(objectName="comboSource")
        for key, text in REPAIR_SOURCES.items():
            self.comboSource.addItem(text, key)
        self.comboSource.currentIndexChanged.connect(lambda *_: self._update_repair_note())
        form.addWidget(_label("品質模式", "muted"))
        form.addWidget(self.comboQuality)
        form.addWidget(_label("補圖來源", "muted"))
        form.addWidget(self.comboSource)
        form.addStretch(1)
        lay.addLayout(form)
        self.labelRepairNote = _label("", "labelRepairNote", wrap=True)
        self.labelRepairNote.setStyleSheet("color:#9a9a9a;")
        lay.addWidget(self.labelRepairNote)
        row = QtWidgets.QHBoxLayout()
        self.btnResplit = QtWidgets.QPushButton("重新拆圖", objectName="btnResplit")
        self.btnResplit.setToolTip("從原圖重新切出這個部件；其他部件不變")
        self.btnRepair = QtWidgets.QPushButton("重新補圖", objectName="btnRepair")
        self.btnResplit.clicked.connect(self.resplit_part)
        self.btnRepair.clicked.connect(self.repair_part)
        row.addWidget(self.btnResplit)
        row.addWidget(self.btnRepair)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(_label("候選（選一個看前後比較；待優化的不能套用）", "section", wrap=True))
        self.listCandidates = QtWidgets.QListWidget(objectName="listCandidates")
        self.listCandidates.setViewMode(QtWidgets.QListView.IconMode)
        self.listCandidates.setFlow(QtWidgets.QListView.LeftToRight)
        self.listCandidates.setWrapping(False)
        self.listCandidates.setIconSize(QtCore.QSize(72, 72))
        self.listCandidates.setGridSize(QtCore.QSize(170, 124))  # 圖示下留三行：來源、檔名、能不能套用
        self.listCandidates.setFixedHeight(130)
        self.listCandidates.setWordWrap(True)
        self.listCandidates.currentItemChanged.connect(lambda *_: self._show_candidate())
        lay.addWidget(self.listCandidates)
        cmp_row = QtWidgets.QHBoxLayout()
        self.previewBefore, self.previewAfter = PreviewLabel("labelBefore"), PreviewLabel("labelAfter")
        for title, w in (("之前", self.previewBefore), ("之後", self.previewAfter)):
            # 捲動區裡的版面依 sizeHint 算高度，Ignored 會被算成 0 而與下方元件重疊：高度固定
            w.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            w.setFixedHeight(170)
            box = QtWidgets.QVBoxLayout()
            box.addWidget(_label(title, "muted"))
            box.addWidget(w)
            cmp_row.addLayout(box)
        lay.addLayout(cmp_row)
        self.labelCandidate = _label("", "labelCandidate", wrap=True)
        lay.addWidget(self.labelCandidate)
        self.btnApplyCandidate = QtWidgets.QPushButton("套用這個候選", objectName="btnApplyCandidate")
        self.btnApplyCandidate.setToolTip("用選取的候選取代這個部件並同步 Viewer；待優化的候選不能套用")
        self.btnApplyCandidate.clicked.connect(self.apply_candidate)
        lay.addWidget(self.btnApplyCandidate)
        lay.addWidget(_label("目前只列出自動補圖試過的來源；補圖與替換功能尚未開放。", "hint", wrap=True))
        return panel

    def _build_params(self):
        panel, lay = _panel()
        head = QtWidgets.QHBoxLayout()
        head.addWidget(_label("動畫參數", "section"))
        head.addStretch(1)
        head.addWidget(_label("調整對象：", "muted"))
        self.comboAnim = QtWidgets.QComboBox(objectName="comboAnim")
        self.comboAnim.setMinimumContentsLength(6)
        self.comboAnim.currentIndexChanged.connect(lambda *_: self._load_params())
        head.addWidget(self.comboAnim)
        lay.addLayout(head)
        grid = QtWidgets.QGridLayout()
        grid.setColumnStretch(1, 1)
        grid.setHorizontalSpacing(10)
        self.sliders, self.value_labels, self.state_labels = {}, {}, {}
        self.labelSpeedNote = _label("", "labelSpeedNote", wrap=True)
        self.labelSpeedNote.setStyleSheet("color:#ffb74d;")
        self.labelSpeedNote.hide()
        state_width = self.fontMetrics().horizontalAdvance("尚未套用") + 8
        for r, key in enumerate(("energy", "speed", "hair", "body")):  # 與參考圖相同的順序
            spec = service.PARAMS[key]
            s = QtWidgets.QSlider(Qt.Horizontal, objectName=f"slider{_cap(key)}")
            s.setRange(round(spec["min"] * 100), round(spec["max"] * 100))
            s.setPageStep(10)
            value = _label("", f"labelValue{_cap(key)}")
            value.setMinimumWidth(value.fontMetrics().horizontalAdvance("250%") + 8)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            st = _label("", f"labelState{_cap(key)}")
            st.setMinimumWidth(state_width)
            reset = QtWidgets.QPushButton("重設", objectName=f"btnReset{_cap(key)}")
            reset.setToolTip(f"這段動畫的{spec['label']}回到預設 {round(spec['default'] * 100)}%（按「套用」後生效）")
            s.valueChanged.connect(lambda v, k=key: self._on_slider(k, v))
            s.sliderPressed.connect(self.debounce.stop)  # 拖曳中不同步
            s.sliderReleased.connect(self._schedule_auto)
            reset.clicked.connect(lambda _=False, k=key: self.sliders[k].setValue(round(service.PARAMS[k]["default"] * 100)))
            grid.addWidget(_label(spec["label"]), r, 0)
            grid.addWidget(s, r, 1)
            grid.addWidget(value, r, 2)
            grid.addWidget(st, r, 3)
            grid.addWidget(reset, r, 4)
            self.sliders[key] = s
            self.value_labels[key] = value
            self.state_labels[key] = st
        lay.addLayout(grid)
        lay.addWidget(self.labelSpeedNote)
        lay.addWidget(self._build_mesh())
        apply_row = QtWidgets.QHBoxLayout()
        self.btnApply = QtWidgets.QPushButton("套用參數並同步 Viewer", objectName="btnApply")
        self.btnApply.setToolTip("把所有尚未套用的修改一次重算並更新 Viewer")
        self.btnDiscard = QtWidgets.QPushButton("放棄修改", objectName="btnDiscard")
        self.btnDiscard.setToolTip("滑桿回到目前 Viewer 顯示的數值")
        self.btnDefaults = QtWidgets.QPushButton("恢復預設", objectName="btnDefaults")
        self.btnDefaults.setToolTip("這段動畫的四個滑桿回到 100%（按「套用」後生效）")
        self.checkAuto = QtWidgets.QCheckBox("自動同步", objectName="checkAuto")
        self.checkAuto.setToolTip("停手 1.5 秒後自動套用；拖曳中不會開始")
        self.btnApply.clicked.connect(self.apply_pending)
        self.btnDiscard.clicked.connect(self.discard_pending)
        self.btnDefaults.clicked.connect(self.reset_defaults)
        self.checkAuto.toggled.connect(lambda on: self._schedule_auto() if on else self.debounce.stop())
        apply_row.addWidget(self.btnApply, 2)
        apply_row.addWidget(self.btnDiscard, 1)
        apply_row.addWidget(self.btnDefaults, 1)
        apply_row.addWidget(self.checkAuto)
        lay.addLayout(apply_row)
        self.labelPending = _label("", "labelPending", wrap=True)
        self.labelPending.setStyleSheet("color:#ffb74d;")
        lay.addWidget(self.labelPending)
        lay.addWidget(_label("調整滑桿只會先記下；按「套用參數並同步 Viewer」才一次重算並更新 Viewer，通常要等數十秒，等待時可以繼續調整下一批。"
                             "範圍：幅度／頭髮／身體 0～250%，速度 50～200%。", "hint", wrap=True))
        prompt = QtWidgets.QHBoxLayout()
        self.editPrompt = QtWidgets.QLineEdit(objectName="editPrompt")
        self.editPrompt.setPlaceholderText("需求輸入，例如：讓角色更活潑，頭髮自然擺動")
        self.btnPrompt = QtWidgets.QPushButton("送出", objectName="btnPrompt")
        self.editPrompt.returnPressed.connect(self.send_prompt)
        self.btnPrompt.clicked.connect(self.send_prompt)
        prompt.addWidget(self.editPrompt, 1)
        prompt.addWidget(self.btnPrompt)
        lay.addLayout(prompt)
        self.labelPromptHint = _label("正在偵測本機 Agent…", "labelPromptHint", wrap=True)
        self.labelPromptHint.setStyleSheet("color:#9a9a9a;")
        lay.addWidget(self.labelPromptHint)
        return panel

    def _build_mesh(self):
        """進階網格設定（預設收合）：改動只記成待套用，與動畫參數一起由「套用參數並同步 Viewer」一次執行。"""
        box = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(box)
        outer.setContentsMargins(0, 4, 0, 0)
        self.btnMeshToggle = QtWidgets.QToolButton(text="進階網格設定 ▸", objectName="btnMeshToggle", checkable=True)
        self.btnMeshToggle.setToolTip("讓部件跟著骨骼彎曲變形（Mesh）；預設不使用")
        outer.addWidget(self.btnMeshToggle)
        self.boxMesh = QtWidgets.QWidget(objectName="boxMesh")
        self.boxMesh.hide()
        self.btnMeshToggle.toggled.connect(lambda on: (self.boxMesh.setVisible(on),
                                                       self.btnMeshToggle.setText(f"進階網格設定 {'▾' if on else '▸'}")))
        outer.addWidget(self.boxMesh)
        lay = QtWidgets.QVBoxLayout(self.boxMesh)
        lay.setContentsMargins(8, 0, 0, 0)
        self.labelMeshNote = _label("", "labelMeshNote", wrap=True)
        self.labelMeshNote.setStyleSheet("color:#ffb74d;")
        self.labelMeshNote.hide()
        lay.addWidget(self.labelMeshNote)
        self.checkMeshEnabled = QtWidgets.QCheckBox("使用網格變形（關閉＝部件整片移動）", objectName="checkMeshEnabled")
        self.checkMeshEnabled.toggled.connect(lambda on: self._set_mesh("enabled", on))
        lay.addWidget(self.checkMeshEnabled)
        row = QtWidgets.QHBoxLayout()
        lo, hi = service.MESH_RANGE
        self.sliderMeshTarget = QtWidgets.QSlider(Qt.Horizontal, objectName="sliderMeshTarget")
        self.sliderMeshTarget.setRange(lo, hi)
        self.sliderMeshTarget.setSingleStep(100)
        self.sliderMeshTarget.setPageStep(500)
        self.spinMeshTarget = QtWidgets.QSpinBox(objectName="spinMeshTarget", minimum=lo, maximum=hi, singleStep=100)
        self.spinMeshTarget.setGroupSeparatorShown(True)
        self.spinMeshTarget.setSuffix(" 面")
        self.spinMeshTarget.setToolTip(f"整個角色的三角面數目標，{lo:,}～{hi:,}；越多越細緻，但檔案越大、播放越吃效能")
        self.sliderMeshTarget.valueChanged.connect(self.spinMeshTarget.setValue)
        self.spinMeshTarget.valueChanged.connect(self.sliderMeshTarget.setValue)
        self.spinMeshTarget.valueChanged.connect(lambda v: self._set_mesh("target", v))
        self.sliderMeshTarget.sliderPressed.connect(self.debounce.stop)
        self.sliderMeshTarget.sliderReleased.connect(self._schedule_auto)
        row.addWidget(_label("目標面數", "muted"))
        row.addWidget(self.sliderMeshTarget, 1)
        row.addWidget(self.spinMeshTarget)
        lay.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(_label("快速選擇", "muted"))
        for n in (500, 1000, 2000, 3000):
            b = QtWidgets.QPushButton(f"{n:,}", objectName=f"btnMeshPreset{n}")
            b.clicked.connect(lambda _=False, n=n: self.spinMeshTarget.setValue(n))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.comboMeshMode = QtWidgets.QComboBox(objectName="comboMeshMode")
        self.comboMeshMode.addItem("自適應（關節與輪廓較密）", "adaptive")
        self.comboMeshMode.addItem("均勻", "uniform")
        self.comboMeshMode.currentIndexChanged.connect(lambda *_: self._set_mesh("mode", self.comboMeshMode.currentData()))
        self.checkMeshLines = QtWidgets.QCheckBox("在預覽上顯示網格線", objectName="checkMeshLines")
        self.checkMeshLines.setToolTip("顯示目前已套用的網格；調整後要按套用才會更新")
        self.checkMeshLines.toggled.connect(lambda *_: self._refresh_preview())
        row.addWidget(_label("分佈", "muted"))
        row.addWidget(self.comboMeshMode)
        row.addWidget(self.checkMeshLines)
        row.addStretch(1)
        lay.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.checkMeshPart = QtWidgets.QCheckBox("選取的部件使用網格", objectName="checkMeshPart")
        self.checkMeshPart.toggled.connect(lambda on: self._set_mesh_part("enabled", on))
        self.spinMeshDensity = QtWidgets.QSpinBox(objectName="spinMeshDensity", minimum=25, maximum=400, singleStep=25)
        self.spinMeshDensity.setSuffix("%")
        self.spinMeshDensity.setToolTip("這個部件分到的面數倍率；100%＝依面積與變形程度自動分配")
        self.spinMeshDensity.valueChanged.connect(lambda v: self._set_mesh_part("density", v / 100))
        row.addWidget(self.checkMeshPart)
        row.addWidget(_label("密度", "muted"))
        row.addWidget(self.spinMeshDensity)
        row.addStretch(1)
        lay.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.btnMeshRegen = QtWidgets.QPushButton("重新產生網格", objectName="btnMeshRegen")
        self.btnMeshRegen.setToolTip("用目前的設定重新產生網格並同步 Viewer（尚未套用的動畫參數一起套用）")
        self.btnMeshRegen.clicked.connect(self.regen_mesh)
        self.btnMeshRestore = QtWidgets.QPushButton("還原上一版網格", objectName="btnMeshRestore")
        row.addWidget(self.btnMeshRegen)
        row.addWidget(self.btnMeshRestore)
        row.addStretch(1)
        lay.addLayout(row)
        self.labelMeshStats = _label("", "labelMeshStats", wrap=True)
        lay.addWidget(self.labelMeshStats)
        return box

    def _build_actions(self):
        panel, lay = _panel()
        grid = QtWidgets.QGridLayout()
        self.btnViewer = QtWidgets.QPushButton("開啟 Viewer", objectName="btnViewer")
        self.btnReanalyze = QtWidgets.QPushButton("重新解析", objectName="btnReanalyze")
        self.btnReanalyze.setToolTip("重新請 AI 分析這張圖的部件並重新生成（不使用上次的分析結果）")
        self.btnPart = QtWidgets.QPushButton("局部補圖", objectName="btnPart")
        self.btnCheck = QtWidgets.QPushButton("品質檢查", objectName="btnCheck")
        self.btnRestore = QtWidgets.QPushButton("版本還原", objectName="btnRestore")
        self.btnExport = QtWidgets.QPushButton("匯出角色資產", objectName="btnExport")
        self.btnExport.setToolTip("Spine 3.8.99 JSON、Atlas、貼圖頁、分層 PNG 與驗證報告")
        self.action_buttons = (self.btnViewer, self.btnCheck, self.btnExport)  # 局部補圖、版本還原見 LOCKED
        for i, b in enumerate((self.btnViewer, self.btnPart, self.btnCheck, self.btnRestore, self.btnExport, self.btnReanalyze)):
            grid.addWidget(b, i // 3, i % 3)
        lay.addLayout(grid)
        self.btnGenerate = QtWidgets.QPushButton("一鍵生成角色", objectName="btnGenerate")
        lay.addWidget(self.btnGenerate)
        self.btnGenerate.clicked.connect(self.generate)
        self.btnViewer.clicked.connect(lambda: self._start("viewer", lambda p, c: service.viewer_open(
            self.workdir, desktop=SELFTEST_DESKTOP if self.automated else None)))
        self.btnReanalyze.clicked.connect(self.reanalyze)
        self.btnCheck.clicked.connect(lambda: self._start("check", lambda p, c: service.check(self.workdir), after=self._after_check))
        self.btnRestore.clicked.connect(lambda: self._start("restore", lambda p, c: service.restore(self.workdir),
                                                            after=lambda r: self._reload()))
        self.btnExport.clicked.connect(self.export)
        self.btnPart.clicked.connect(self.replace_part)
        return panel

    def _build_status(self):
        panel, lay = _panel()
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(4)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(_label("目前階段：", "muted"))
        self.labelStatus = _label("就緒", "labelStatus")
        self.labelStatus.setMinimumWidth(220)
        row.addWidget(self.labelStatus, 2)
        self.labelElapsed = _label("", "labelElapsed")
        self.labelElapsed.setMinimumWidth(self.labelElapsed.fontMetrics().horizontalAdvance("上次用時 999 秒") + 8)
        row.addWidget(self.labelElapsed)
        self.progress = QtWidgets.QProgressBar(objectName="progressJob")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(12)
        row.addWidget(self.progress, 3)
        self.labelResult = _label("", "labelResult")
        self.labelResult.setMinimumWidth(110)
        row.addWidget(self.labelResult)
        self.btnCancel = QtWidgets.QPushButton("取消", objectName="btnCancel")
        self.btnCancel.setToolTip(CANCEL_TIP)
        self.btnCancel.clicked.connect(self.cancel_job)
        self.btnRetry = QtWidgets.QPushButton("重試", objectName="btnRetry")
        self.btnRetry.setToolTip("以相同內容再執行一次")
        self.btnRetry.clicked.connect(self.retry)
        self.btnRetry.hide()
        row.addWidget(self.btnCancel)
        row.addWidget(self.btnRetry)
        lay.addLayout(row)
        row2 = QtWidgets.QHBoxLayout()
        self.labelViewer = _label("Viewer：未開啟", "labelViewer")
        self.labelSync = _label("最後同步：—", "labelSync")
        self.labelReload = _label("", "labelReload")
        for w in (self.labelViewer, self.labelSync, self.labelReload):
            row2.addWidget(w)
            row2.addSpacing(18)
        row2.addStretch(1)
        self.btnLog = QtWidgets.QToolButton(text="進階紀錄 ▸", objectName="btnLog", checkable=True)
        self.btnLog.toggled.connect(self._toggle_log)
        row2.addWidget(self.btnLog)
        lay.addLayout(row2)
        # 品質檢查結果、錯誤原因與進階紀錄在這個區塊裡捲動：內容再多也不會把上方的區塊擠小
        self.labelError = _label("", "labelError", wrap=True)
        self.labelError.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.labelError.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.labelError.hide()
        scroll = QtWidgets.QScrollArea(objectName="scrollResult", widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(40)
        scroll.setWidget(self.labelError)
        lay.addWidget(scroll, 1)
        self.textLog = QtWidgets.QPlainTextEdit(objectName="textLog", readOnly=True)
        self.textLog.setMaximumBlockCount(2000)
        self.textLog.setMinimumHeight(60)
        self.textLog.hide()
        lay.addWidget(self.textLog, 1)
        # 最小高度先留好進階紀錄的位置：展開紀錄時分隔條不必讓出空間，上方區塊不會被擠小
        panel.setMinimumHeight(panel.minimumSizeHint().height() + self.textLog.minimumHeight() + lay.spacing())
        return panel

    # ---------- Agent ----------
    def _detect_agent(self):
        self._detector = Job("detect", lambda p, c: {"found": agent.detect()}, self)
        self._detector.done.connect(lambda r: self._set_agent(r["found"]))
        self._detector.start()

    def _agents(self):
        """目前 AI 設定下可以用的 Agent（依嘗試順序）。"""
        return _usable(self.agent_info, self.ai["provider"])

    def _set_agent(self, found):
        self.agent_info = found or {}
        usable = self._agents()
        self.labelPromptHint.setText(
            f"由本機的 {AGENT_NAMES[usable[0]]} 把描述換成動畫參數並同步（文字會送到它的雲端服務）。" if usable else
            "需求輸入暫不可用：目前沒有可用的 AI（到「AI 設定」看安裝與登入狀態）。滑桿調整不受影響。")
        self._update_enabled()

    # ---------- 專案 ----------
    def _refresh_recent(self):
        self.comboRecent.blockSignals(True)
        self.comboRecent.clear()
        self.comboRecent.addItem("最近專案", None)
        for wd in _recent_workdirs():
            self.comboRecent.addItem(Path(wd).name, wd)
            self.comboRecent.setItemData(self.comboRecent.count() - 1, wd, Qt.ToolTipRole)
        self.comboRecent.blockSignals(False)

    def open_project(self, workdir):
        if self.job is not None:
            return
        result = service.open_project(workdir)
        if not _ok(result):
            self._show_result(result)
            return
        self._set_project(result)
        self._refresh_recent()
        self._log(f"開啟專案 {result['workdir']}")

    def import_image(self, image):
        if self.job is not None:
            return
        result = service.new_project(image, self.out_root)
        if not _ok(result):
            self._show_result(result)
            return
        self.open_project(result["workdir"])
        self.image = result["image"]  # 新專案還沒有產物可推回原圖時，以匯入的圖為準
        self.btnShowSource.setChecked(True)  # 新圖片還沒有分層結果：顯示原圖
        self._refresh_preview()

    def _reload(self):
        if self.workdir:
            result = service.open_project(self.workdir)
            if _ok(result):
                image = self.image
                self._set_project(result)
                self.image = self.image or image

    def _set_project(self, info):
        info = info or {}
        if info.get("workdir") != self.workdir:  # 換專案：上一個專案沒套用的修改不帶過來
            self.pending.clear()
            self.inflight.clear()
            self.param_state.clear()
            self.mesh_pending.clear()
            self._retry = None
            self.btnRetry.hide()
            self.candidates.clear()
            self._applied = None
            self._checked = False
        self.workdir = info.get("workdir")
        self.defects = info.get("defects") or []
        self.image = info.get("image")
        has = self.workdir is not None
        self.labelProject.set_full(info.get("name") or Path(self.workdir).name if has else "（未開啟）",
                                   self.workdir if has else "尚未開啟專案")
        current = self.listParts.currentItem().text() if self.listParts.currentItem() else None
        self.listParts.blockSignals(True)
        self.listParts.clear()
        for name in info.get("parts", []):
            item = QtWidgets.QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked if name in self.hidden_parts else Qt.Checked)
            item.setToolTip(service.part_label(name))
            self.listParts.addItem(item)
            if name == current:
                self.listParts.setCurrentItem(item)
        self.listParts.blockSignals(False)
        self._mark_defects()
        self._update_repair_note()
        self._show_part_info()
        motions = info.get("motions") or ["idle", "happy"]  # 新專案還沒有動畫：預設 Idle＋Happy（實測新專案只勾 Idle）
        for key, b in self.anim_buttons.items():
            b.setChecked(key == "idle" or key in motions)
        self.params = info.get("params", {})
        for (m, k), v in list(self.pending.items()):  # 已經是這個值（例如需求轉參數剛套用）：不再算尚未套用
            if abs(self.params.get(m, {}).get(k, service.PARAMS[k]["default"]) - v) < 1e-6:
                self.pending.pop((m, k))
        target = self.comboAnim.currentData()
        self.comboAnim.blockSignals(True)
        self.comboAnim.clear()
        for key in self.params:
            self.comboAnim.addItem(ANIM_LABELS.get(key, key), key)
        idx = self.comboAnim.findData(target if target in self.params else "happy")
        self.comboAnim.setCurrentIndex(max(idx, 0))
        self.comboAnim.blockSignals(False)
        self._load_params()
        self.mesh = service.mesh_status(self.workdir) if has else {}
        self._load_mesh()
        self._refresh_stages(info.get("stages"))
        self._refresh_preview()
        self._show_viewer(info.get("viewer") or {})

    def _refresh_stages(self, stages=None):
        if stages is None:
            stages = service.stages(self.workdir) if self.workdir else {}
        for key in self.stage_marks:
            self._mark_stage(key, bool(stages.get(key)))
        self._update_enabled()

    def _mark_stage(self, key, done):
        mark, state = self.stage_marks[key]
        mark.setText("✔" if done else "○")
        mark.setStyleSheet(f"color:{'#8fd18f' if done else '#8a8a8a'};")
        state.setText("已完成" if done else "未完成")
        state.setStyleSheet(f"color:{'#8fd18f' if done else '#9a9a9a'};")

    def _refresh_preview(self):
        if not self.workdir:
            self.preview.set_image(None, "尚未開啟角色\n拖入 PNG／JPG 或專案資料夾")
            return
        part = self._selected_part()
        boxes = [d["bbox"] for d in self._part_defects(part) if isinstance(d.get("bbox"), list)] if part else []
        if self.btnShowPart.isChecked():
            img, (x, y) = service.part_image(self.workdir, part) if part else (None, (0, 0))
            self.preview.set_image(_qimage(img), "這個部件沒有圖層" if part else "先在部件清單選一個部件",
                                   [(bx - x, by - y, w, h) for bx, by, w, h in boxes],  # 缺陷框是原圖座標：換成部件圖層座標
                                   self._mesh_lines(part, (x, y)) if part else [])
        elif self.btnShowLayers.isChecked():
            img = service.layer_preview(self.workdir, hidden=tuple(self.hidden_parts), highlight=part)
            self.preview.set_image(_qimage(img), "還沒有分層結果\n按「一鍵生成角色」產生", boxes, self._mesh_lines())
        else:
            self.preview.set_image(self.image, "找不到原圖", boxes, self._mesh_lines())

    def _show_viewer(self, info):
        running = info.get("running")
        self.labelViewer.setText("Viewer：執行中" if running else "Viewer：未開啟")
        self.labelViewer.setToolTip(f"PID {info.get('pid')}" if running else "")  # pid 只放提示與進階紀錄
        last = info.get("last_sync") or ""
        self.labelSync.setText(f"最後同步：{last[11:16] if len(last) >= 16 else '—'}")  # ISO 時間只顯示時:分
        self.labelSync.setToolTip(last)
        self.labelReload.setText("Viewer 會自動更新" if running else "")

    def _load_params(self):
        """滑桿顯示＝已套用（或正在套用）的值，再蓋上尚未套用的值。"""
        motion = self.comboAnim.currentData()
        for key, s in self.sliders.items():
            v = self.pending.get((motion, key), self._base(motion, key))
            s.blockSignals(True)
            s.setValue(round(v * 100))
            s.blockSignals(False)
            self.value_labels[key].setText(f"{s.value()}%")
            s.setEnabled(motion is not None)
        self._update_speed_note()
        self._show_param_states()

    def _update_speed_note(self):
        """速度會讓動畫短於品質檢查下限時提示（下限由 service 從 validator 取得）。"""
        note = service.speed_note(self.workdir, self.comboAnim.currentData(), self.sliders["speed"].value() / 100) \
            if getattr(self, "workdir", None) else ""
        self.labelSpeedNote.setText(note)
        self.labelSpeedNote.setVisible(bool(note))

    # ---------- 參數：滑桿只改暫存值；套用時一次寫入、一次同步 ----------
    def _base(self, motion, key):
        """滑桿比較的基準：正在套用的值，否則已套用的值。"""
        return self.inflight.get((motion, key), self.params.get(motion, {}).get(key, service.PARAMS[key]["default"]))

    def _on_slider(self, key, v):
        self.value_labels[key].setText(f"{v}%")
        if key == "speed":
            self._update_speed_note()
        motion = self.comboAnim.currentData()
        if self.workdir is None or motion is None:
            return
        if abs(v / 100 - self._base(motion, key)) < 1e-6:
            self.pending.pop((motion, key), None)
            self._settle((motion, key))
        else:
            self.pending[(motion, key)] = v / 100
            self.param_state[(motion, key)] = "pending"
        self._show_param_states()
        self._schedule_auto()

    def _show_param_states(self):
        motion = self.comboAnim.currentData()
        for key, lab in self.state_labels.items():
            text, color = PARAM_STATE.get(self.param_state.get((motion, key)), ("", "#9a9a9a"))
            lab.setText(text)
            lab.setStyleSheet(f"color:{color};")
        n = len(self.pending) + len(self.mesh_pending)
        self.labelPending.setText(f"{n} 項修改尚未套用" + ("（停手 1.5 秒後自動套用）" if self.checkAuto.isChecked() else "")
                                  if n else "")
        self._update_param_buttons()

    def _update_param_buttons(self):
        has = self.workdir is not None and self.comboAnim.currentData() is not None
        self.btnApply.setEnabled(has and self._has_pending() and self.job is None)
        self.btnDiscard.setEnabled(self._has_pending())
        self.btnDefaults.setEnabled(has)

    def _has_pending(self):
        return bool(self.pending or self.mesh_pending)

    def _dragging(self):
        return any(s.isSliderDown() for s in (*self.sliders.values(), self.sliderMeshTarget))

    def _schedule_auto(self):
        if self.checkAuto.isChecked() and self._has_pending() and not self._dragging():
            self.debounce.start()

    def _auto_fire(self):
        if not self._has_pending() or self._dragging():
            return  # 放開時會重新計時
        if self.job is not None:
            self.followup = True  # 只記一個：結束後用最新的值再跑一次
            return
        self.apply_pending()

    def _settle(self, key):
        """沒有尚未套用的值了：正在套用的顯示處理中，其餘不標狀態。"""
        if key in self.inflight:
            self.param_state[key] = "processing"
        else:
            self.param_state.pop(key, None)

    def discard_pending(self):
        """只放棄還沒送出的修改；正在套用的這一批不受影響。"""
        self.debounce.stop()
        self.followup = False
        for key in list(self.pending):
            self.pending.pop(key)
            self._settle(key)
        self.mesh_pending.clear()
        self._load_params()
        self._load_mesh()

    def reset_defaults(self):
        for key, s in self.sliders.items():
            s.setValue(round(service.PARAMS[key]["default"] * 100))

    def apply_pending(self):
        if not self._has_pending() or self.workdir is None or self.job is not None:
            return
        self.debounce.stop()
        if not self._resolve_external():
            return
        batch, self.inflight = dict(self.pending), dict(self.pending)
        self.pending.clear()
        mesh_batch = dict(self.mesh_pending)
        mesh = {"mesh": {k: self._mesh_value(k) for k in MESH_DEFAULTS}} if mesh_batch else {}  # 只有改了網格才帶
        self.mesh_pending.clear()
        changes = {}
        for (motion, key), v in batch.items():  # 預設值＝移除覆寫
            changes.setdefault(motion, {})[key] = None if abs(v - service.PARAMS[key]["default"]) < 1e-6 else v
        for key in batch:
            self.param_state[key] = "processing"
        wd = self.workdir

        self._start("animate", lambda p, c: service.apply_params(wd, progress=p, cancelled=c, changes=changes, **mesh),
                    after=lambda r: self._after_apply(r, batch, mesh_batch))
        self._show_param_states()

    def _resolve_external(self):
        """套用前比對：別的程式（命令列、AI）在載入後改過的參數若與尚未套用的修改重疊，先問，不自行覆蓋。
        選保留外部的值：那幾項修改放棄，其餘照常套用。回傳是否還有要套用的修改。"""
        fresh = service.get_params(self.workdir)
        value = lambda table, m, k: table.get(m, {}).get(k, service.PARAMS[k]["default"])
        moved = sorted(key for key in self.pending if abs(value(fresh, *key) - value(self.params, *key)) > 1e-6)
        self.params = fresh
        if moved:
            names = "、".join(f"{ANIM_LABELS.get(m, m)} 的{service.PARAMS[k]['label']}" for m, k in moved)
            if not self._ask("參數已在別處更新", f"{names}在你調整後被其他程式（例如 AI 或命令列）改過。\n\n要用你調整的值覆蓋嗎？",
                             "用我的值覆蓋", "保留外部的值"):
                for key in moved:
                    self.pending.pop(key)
                    self._settle(key)
        self._load_params()
        return self._has_pending()

    def _after_apply(self, result, batch, mesh_batch=None):
        """service 回的 params 是操作後的參數：這批值已寫進去＝已套用（缺 Viewer 時也是）。取消：滑桿回到還原後的值。
        失敗：這批值放回尚未套用，可以重試。處理中又改過的維持尚未套用。"""
        self.inflight = {}
        if "params" in result:
            self.params = result["params"]
        elif _ok(result):
            for (motion, key), v in batch.items():
                self.params.setdefault(motion, {})[key] = v
        cancelled = result.get("status") == "cancelled"
        for (motion, key), v in batch.items():
            now = self.params.get(motion, {}).get(key, service.PARAMS[key]["default"])
            if (motion, key) in self.pending:  # 處理中又改過：已經是現在的值就不算尚未套用
                if abs(self.pending[(motion, key)] - now) < 1e-6:
                    self.pending.pop((motion, key))
                    self.param_state.pop((motion, key), None)
                continue
            applied = abs(now - v) < 1e-6
            if not applied and not cancelled:
                self.pending[(motion, key)] = v  # 保留可重試
            self.param_state[(motion, key)] = "applied" if applied else "cancelled" if cancelled else "failed"
        if "mesh" in result:
            self.mesh = result["mesh"]
        failed = result.get("status") in ("FAIL", "needs_input")
        for key, v in (mesh_batch or {}).items():  # 沒寫進去的網格設定放回尚未套用（處理中又改過的以新值為準）
            if not cancelled and (failed or self.mesh.get(key, v) != v):
                self.mesh_pending.setdefault(key, v)
        self._load_params()
        self._load_mesh()

    def apply_now(self):
        """「建立基礎動畫」：有尚未套用的修改就一起套用，沒有就以目前參數重算一次。"""
        if self._has_pending():
            self.apply_pending()
        else:
            wd = self.workdir
            self._start("animate", lambda p, c: service.apply_params(wd, progress=p, cancelled=c), after=lambda r: self._reload())

    # ---------- 網格：控制項只改暫存值，與動畫參數一起套用 ----------
    def _mesh_value(self, key):
        return self.mesh_pending.get(key, self.mesh.get(key, MESH_DEFAULTS[key]))

    def _set_mesh(self, key, value):
        if self._mesh_loading or self.workdir is None:
            return
        if value == self.mesh.get(key, MESH_DEFAULTS[key]):
            self.mesh_pending.pop(key, None)
        else:
            self.mesh_pending[key] = value
        self._show_param_states()
        self._show_mesh_stats()
        self._schedule_auto()

    def _set_mesh_part(self, field, value):
        part = self._selected_part()
        if part is None or self._mesh_loading:
            return
        per_part = {k: dict(v) for k, v in self._mesh_value("per_part").items()}
        # 密度一定帶（核心存的形狀，套用後才比得出「已套用」）；enabled 只在使用者勾過才寫：
        # 勾選框沒勾可能只是 Mesh 整體關著或這個部件退回 region，只調密度不能把它固定成不用網格
        per_part.setdefault(part, {"density": self.spinMeshDensity.value() / 100})[field] = value
        self._set_mesh("per_part", per_part)

    def _load_mesh(self):
        """控制項顯示＝已套用的網格設定，再蓋上尚未套用的值；核心沒有網格功能時整區停用並說明。"""
        self._mesh_loading = True
        self.checkMeshEnabled.setChecked(bool(self._mesh_value("enabled")))
        self.spinMeshTarget.setValue(int(self._mesh_value("target")))
        self.comboMeshMode.setCurrentIndex(max(0, self.comboMeshMode.findData(self._mesh_value("mode"))))
        part = self._selected_part()
        cfg = self._mesh_value("per_part").get(part, {}) if part else {}
        self.checkMeshPart.setChecked(bool(cfg.get("enabled", self.mesh.get("parts", {}).get(part, {}).get("type") == "mesh")))
        self.spinMeshDensity.setValue(round(cfg.get("density", 1.0) * 100))
        self._mesh_loading = False
        unavailable = self.mesh.get("status") == "unavailable"
        self.labelMeshNote.setText(f"{service.NO_MESH}，網格設定暫時不能使用；動畫參數與其他功能照常可用。" if unavailable else "")
        self.labelMeshNote.setVisible(unavailable)
        self._show_mesh_stats()
        self._update_mesh_enabled()

    def _update_mesh_enabled(self):
        usable = self.workdir is not None and self.mesh.get("status") != "unavailable"
        why = "" if usable else service.NO_MESH if self.workdir else "請先開啟專案"
        part_why = why or ("" if self._selected_part() else "先在左側部件清單選一個部件")
        idle = self.job is None
        presets = [b for b in self.boxMesh.findChildren(QtWidgets.QPushButton) if b.objectName().startswith("btnMeshPreset")]
        for w, ok, tip in ((self.checkMeshEnabled, usable, why), (self.sliderMeshTarget, usable, why),
                           (self.spinMeshTarget, usable, why), (self.comboMeshMode, usable, why),
                           (self.checkMeshLines, usable, why), (self.checkMeshPart, not part_why, part_why),
                           (self.spinMeshDensity, not part_why, part_why), (self.btnMeshRegen, usable and idle, why),
                           *((b, usable, why) for b in presets)):
            w.setEnabled(ok)
            base = w.property("baseTip")  # 停用原因蓋掉提示；重新可用時要放回原本的說明
            if base is None:
                w.setProperty("baseTip", base := w.toolTip())
            w.setToolTip(tip if not ok and tip else base)

    def _show_mesh_stats(self):
        """目標與實際面數、頂點數、使用網格的部件與相容性警告（美術看得懂的字）。"""
        m = self.mesh
        if not self.workdir or m.get("status") == "unavailable":
            text = ""
        elif "triangles" not in m:
            text = f"目前無法讀取網格狀態：{service.plain(m.get('message', ''))}"
        elif not m.get("enabled"):
            text = "目前沒有使用網格（部件整片移動）。"
        else:
            used = [service.part_label(p) for p, v in (m.get("parts") or {}).items() if v.get("type") == "mesh"]
            text = (f"目標 {m.get('target', 0):,} 面｜實際 {m['triangles']:,} 面、{m.get('vertices', 0):,} 個頂點\n"
                    f"使用網格的部件（{len(used)} 個）：{'、'.join(used) or '沒有'}")
            if m.get("warnings"):
                text += "\n提醒：" + "；".join(service.plain(str(w)) for w in m["warnings"])
        if self.mesh_pending:
            text += ("\n" if text else "") + "網格設定已修改，按「套用參數並同步 Viewer」後生效。"
        self.labelMeshStats.setText(text)

    def regen_mesh(self):
        """用目前的設定重新產生網格：與尚未套用的動畫參數一起，一次套用。"""
        self.mesh_pending.setdefault("target", self._mesh_value("target"))
        self.apply_pending()

    def _mesh_lines(self, part=None, offset=(0, 0)):
        """預覽上的網格線（已套用的網格，原圖座標換成目前檢視的座標）：[((x1, y1), (x2, y2))]。"""
        if not (self.workdir and self.checkMeshLines.isChecked() and self.checkMeshLines.isEnabled()):
            return []
        ox, oy = offset
        lines = []
        for name, m in service.mesh_preview(self.workdir).items():
            if not isinstance(m, dict) or name in self.hidden_parts or (part and name != part):
                continue
            v, t = m.get("vertices", []), m.get("triangles", [])
            for i in range(0, len(t) - 2, 3):
                a, b, c = ((v[j][0] - ox, v[j][1] - oy) for j in t[i:i + 3])
                lines += [(a, b), (b, c), (c, a)]
        return lines

    # ---------- 工作 ----------
    def _update_enabled(self):
        busy = self.job is not None
        has = self.workdir is not None
        for key, btn in self.stage_buttons.items():
            ok, why = service.can_run(self.workdir, key) if has else (False, "請先匯入角色圖片或開啟專案")
            btn.setEnabled(ok and not busy)
            btn.setToolTip("從這裡接續執行（已完成的階段會略過）" if ok else f"無法執行：{why}")
        for b in self.action_buttons:
            b.setEnabled(has and not busy)
        self.btnGenerate.setEnabled(has and not busy)
        self.btnCancel.setEnabled(busy and self.job.kind in CANCELLABLE)
        self.btnRetry.setEnabled(not busy)
        for b in (self.btnImport, self.btnOpen, self.comboRecent):
            b.setEnabled(not busy)
        available = bool(self._agents())
        self.editPrompt.setEnabled(available and has)
        self.btnPrompt.setEnabled(available and has and not busy)
        self.btnReanalyze.setEnabled(available and has and not busy)
        self.btnReanalyze.setToolTip("重新請 AI 分析這張圖的部件並重新生成（不使用上次的分析結果）" if available else
                                     "目前沒有可用的 AI：到「AI 設定」檢查")
        part = has and self._selected_part() is not None
        self.btnResplit.setEnabled(part and not busy)
        c = self._candidate()
        self.btnApplyCandidate.setEnabled(bool(part and not busy and c and c["ok"] and c.get("png")))
        self._update_param_buttons()
        self._update_mesh_enabled()

    def _start(self, kind, fn, after=None):
        """同一時間只跑一個工作；進行中再觸發一律不啟動。after(result) 在結束後於 UI 執行緒呼叫。"""
        if self.job is not None or self.workdir is None:
            if self.job is not None:
                self.statusBar().showMessage("目前有工作進行中，請等它完成或按「取消」", 5000)
            return False
        self.job = Job(kind, fn, self)
        self.job.progressed.connect(self._on_progress)
        self.job.done.connect(lambda result, a=after: self._on_done(result, a))
        self.labelError.hide()
        self.btnRetry.hide()
        self.labelResult.setText("進行中…")
        self.labelResult.setStyleSheet("color:#c9d1de;")
        self.labelStatus.setText(KIND_PLAIN.get(kind, "處理中"))
        self.progress.setRange(0, 0)
        self._t0 = time.time()
        self.labelElapsed.setText("已等 0 秒")
        self.tick.start()
        if kind in ("generate", "agent-generate", "reanalyze"):
            self.stage_poll.start()
        self._log(f"開始：{kind}")
        self._update_enabled()
        self.job.start()
        return True

    def _tick(self):
        self.labelElapsed.setText(f"已等 {int(time.time() - self._t0)} 秒")

    def _on_progress(self, stage, fraction, message, reused=False):
        kind = self.job.kind if self.job else ""
        text = KIND_PLAIN.get(stage, "處理中") if stage == kind else STAGE_PLAIN.get(stage, KIND_PLAIN.get(kind, "處理中"))
        self.labelStatus.setText(text + ("（沿用既有結果）" if reused else ""))
        if fraction >= 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(fraction * 100))
        else:
            self.progress.setRange(0, 0)  # 不確定進度：忙碌動畫
        self._log((f"{stage}：{message}" if message else stage) + ("（沿用既有結果）" if reused else ""))

    def _poll_stages(self):
        """產物修改時間晚於工作開始的階段＝這次已完成；第一個未完成的就是目前階段。"""
        if not self.workdir:
            return
        wd = Path(self.workdir)
        done = [s for s in service.STAGES
                if (wd / service.OUTPUTS[s]).exists() and (wd / service.OUTPUTS[s]).stat().st_mtime >= self._t0 - 1]
        current = next((s for s in service.STAGES if s not in done), None)
        for key in self.stage_marks.keys() & set(done):
            self._mark_stage(key, True)
        self.labelStatus.setText(f"{STAGE_PLAIN[current]}（第 {len(done) + 1}/{len(service.STAGES)} 步）" if current
                                 else STAGE_PLAIN["viewer"])
        self.progress.setRange(0, 100)
        self.progress.setValue(int(len(done) / len(service.STAGES) * 95))

    def _on_done(self, result, after):
        self.stage_poll.stop()
        self.tick.stop()
        job = self.job
        job.wait()
        self.job = None
        self.progress.setRange(0, 100)
        self.progress.setValue(0)  # 閒置時不留滿格，結果看右邊的文字
        self.labelStatus.setText("就緒")
        self.labelElapsed.setText(f"上次用時 {int(time.time() - self._t0)} 秒")
        self._show_result(result, job.kind)
        retry = result.get("status") in ("FAIL", "BLOCKED", "cancelled") and not _findings(result, job.kind)
        self._retry = (job.kind, job.fn, after) if retry else None
        self.btnRetry.setVisible(retry)
        for name, step in (result.get("steps") or {}).items():
            if isinstance(step, dict):
                self._log(f"  {name}：{step.get('status', '')} {step.get('detail') or step.get('message') or ''}".rstrip())
        if result.get("agent_calls") is not None:
            self._log(f"  呼叫 AI {result['agent_calls']} 次" + ("（沿用上次的分析結果）" if result.get("cache") == "hit" else ""))
        if result.get("detail") and not _ok(result):
            self._log(str(result["detail"]))
        if self.workdir:
            self._refresh_stages()
            self._show_viewer(service.viewer_status(self.workdir))
        if after:
            after(result)
        self._update_enabled()
        if self.followup and self.job is None:
            self.followup = False
            if self.checkAuto.isChecked() and not self.debounce.isActive():
                self._auto_fire()

    def _show_result(self, result, kind=None):
        """主畫面只放白話：原始訊息與技術細節進「進階紀錄」。"""
        status = result.get("status", "FAIL")
        ok, found = status in OK, _findings(result, kind)
        shown = QUALITY_TEXT[status] if found else STATUS_TEXT.get(status, status)
        self.labelResult.setText(shown)
        self.labelResult.setStyleSheet(f"color:{'#8fd18f' if ok else WARN if status == 'cancelled' or found else '#ff8a80'}; font-weight:600;")
        self.labelError.setStyleSheet(f"color:{WARN};" if found else "")  # 空字串＝回到 QSS 的錯誤紅
        raw = result.get("message", "")
        self._log(f"{shown}：{raw}" + (f"（下一步：{result['next']}）" if result.get("next") else ""))
        if "Traceback" in str(result.get("detail", "")):
            message, nxt = service.UNEXPECTED, service.UNEXPECTED_NEXT
        else:
            message, nxt = service.plain(raw), service.plain(result.get("next", ""))
        if ok:
            self.labelError.hide()
            self.statusBar().showMessage(message, 10000)
        else:
            self.labelError.setText(f"原因：{message}" + (f"\n下一步：{nxt}" if nxt else ""))
            self.labelError.show()

    def cancel_job(self):
        if self.job is not None and self.job.kind in CANCELLABLE:
            self.job.cancel()
            self._log("已要求取消：目前的步驟做完就停，專案回到操作前")
            self.labelStatus.setText("取消中（目前的步驟做完就停）")

    def retry(self):
        if self._retry is None:
            return
        kind, fn, after = self._retry
        if kind == "animate" and self._has_pending():  # 暫存值保留著：照原本的流程再套用一次
            self.apply_pending()
        else:
            self._start(kind, fn, after)

    def run_stage(self, key):
        ok, why = service.can_run(self.workdir, key) if self.workdir else (False, "請先開啟專案")
        if not ok:
            self.statusBar().showMessage(f"無法執行：{why}", 10000)
            return
        if key == "validate":
            self._start("check", lambda p, c: service.check(self.workdir), after=self._after_check)
        elif key == "animate":
            self.apply_now()
        else:  # 拆圖、補圖、骨架沒有單獨的 service 函式：以 resume 接續整個流程（已完成的階段略過）
            self.generate()

    def selected_anims(self):
        return [k for k, b in self.anim_buttons.items() if b.isChecked()]

    def generate(self):
        motions, wd, image = self.selected_anims(), self.workdir, self.image  # 工作目錄可能在使用者選的輸出位置：傳工作目錄＋原圖
        self._start("generate", lambda p, c: service.generate(wd, motions, progress=p, cancelled=c, image=image),
                    after=self._after_generate)

    def _after_generate(self, result):
        if result.get("status") == "needs_input":
            self._ask_agent()
        else:
            self._reload()

    def _ask(self, title, text, yes, no):
        """兩個按鈕的確認對話框；回傳是否按了 yes。"""
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, title, text, parent=self)
        box.setObjectName("dialogAsk")
        ok = box.addButton(yes, QtWidgets.QMessageBox.AcceptRole)
        box.addButton(no, QtWidgets.QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    def _consent(self, agents):
        """第一次把圖片交給這些 Agent 前取得同意（記在使用者設定）。"""
        if service.consented(agents):
            return True
        names = "、".join(f"{AGENT_NAMES[a]}（{CLOUD[a]}）" for a in agents)
        ok = self._ask("把圖片交給 AI 分析",
                       f"這張圖片會經由本機的 {names} 送到它的雲端服務，分析出各部件的位置；分析結果只存在這台電腦。\n\n"
                       "同意後，之後交給同一個 AI 時不再詢問。", "同意並繼續", "不同意")
        if ok:
            service.give_consent(agents)
        return ok

    def _ask_agent(self, refresh=False):
        agents, chosen = self._agents(), self.ai["provider"]
        if not agents:
            msg = (f"「AI 設定」選的是 {AGENT_NAMES[chosen]}，但它目前無法使用，所以沒有分析這張圖（不會改用其他 AI）。"
                   if chosen != "auto" else
                   "這張新圖片還沒有部件設定（parts.json），而本機沒有可用的 Claude Code 或 Codex 可以分析它。")
            self._show_result({"status": "needs_input", "message": msg,
                               "next": "到「AI 設定」檢查安裝與登入，或把這張圖的部件設定檔（<圖名>.parts.json）放在圖片旁，再按「一鍵生成角色」。"})
            return
        if not self.image:
            self._show_result({"status": "needs_input", "message": "找不到這個專案的原圖，無法交給 AI 分析。",
                               "next": "用「匯入角色圖片」重新選擇這張圖。"})
            return
        if not self._consent(agents):
            self._show_result({"status": "cancelled", "message": "沒有把圖片交給 AI，也沒有呼叫任何 AI。",
                               "next": "可以改為提供這張圖的部件設定檔（<圖名>.parts.json，放在圖片旁），再按「一鍵生成角色」。"})
            return
        wd, image, motions, ai = self.workdir, self.image, self.selected_anims(), dict(self.ai)

        def work(p, c):
            p("agent", None, "AI 正在分析角色（可能需要幾分鐘）")
            made = agent.make_parts(image, wd, which=None if ai["provider"] == "auto" else ai["provider"],
                                    timeout=ai["timeout"], retries=ai["retries"], model=ai["model"] or None, refresh=refresh)
            info = {k: made.get(k) for k in ("agent", "agent_calls", "cache")}
            if not _ok(made):
                return made
            if c():
                return {**made, "status": "cancelled", "message": "已取消：部件設定已存好，尚未生成"}
            r = service.generate(wd, motions, progress=p, cancelled=c, image=image)
            return {**r, **info}
        self._start("reanalyze" if refresh else "agent-generate", work, after=lambda r: self._reload())

    def reanalyze(self):
        if self._ask("重新解析", "會重新請 AI 分析這張圖的部件，再重新生成角色（不使用上次的分析結果）；已調整的動畫參數會保留。\n\n"
                     "確定要重新解析嗎？", "重新解析", "取消"):
            self._ask_agent(refresh=True)

    def send_prompt(self):
        text = self.editPrompt.text().strip()
        if not text or not self._agents() or self.workdir is None:
            return
        wd, motion, ai = self.workdir, self.comboAnim.currentData(), dict(self.ai)

        def work(p, c):
            p("agent", None, "AI 正在把需求換成參數")
            r = agent.adjust_motion(wd, text, which=None if ai["provider"] == "auto" else ai["provider"], motion=motion,
                                    timeout=ai["timeout"], retries=ai["retries"], model=ai["model"] or None)
            if not _ok(r) or c():
                return r
            applied = service.apply_params(wd, progress=p, cancelled=c, changes=r["updates"])
            return {**applied, "message": f"{r.get('message', '')}；{applied.get('message', '')}", "agent_calls": r.get("agent_calls")} \
                if _ok(applied) else applied
        if self._start("prompt", work, after=lambda r: self._reload()):
            self._log(f"需求：{text}")
            self.editPrompt.clear()

    def export(self):
        target = QtWidgets.QFileDialog.getExistingDirectory(self, "選擇匯出資料夾")
        if target:
            wd = self.workdir
            self._start("export", lambda p, c: service.export_assets(wd, target), after=self._after_export)

    def _after_export(self, result):
        path = result.get("path")
        note = f"\n\n{result['note']}" if result.get("note") else ""
        if self.automated:  # --selftest：沒有人可以回答對話框
            return
        if _ok(result) and path and self._ask("匯出完成", f"角色資產已匯出到：\n{path}{note}", "開啟資料夾", "關閉"):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))

    def replace_part(self):
        item = self.listParts.currentItem()
        if item is None:
            self.statusBar().showMessage("請先在左側部件清單選一個部件", 10000)
            return
        part = item.text()
        png, _ = QtWidgets.QFileDialog.getOpenFileName(self, f"選擇取代「{service.part_label(part)}」的 PNG", "", "PNG (*.png)")
        if png:
            self._part_work(service.replace_part, part, png=png)

    def _part_changed(self):
        """部件改過：預覽、問題標記（核心改圖層時會清掉舊的品質報告）與前後比較跟著更新。"""
        if self.workdir:
            self.defects = service.defects(self.workdir)
        self._mark_defects()
        self._show_part_info()
        self._refresh_preview()

    def _after_part(self, result, part, run, png=None):
        """只更新了這個部件；相鄰部件若也會受影響（service 回 affected），問要不要一併更新。
        被品質檢查擋下（BLOCKED，已還原）：這個結果成為不能套用的候選，標出原因。"""
        status, found = result.get("status"), result.get("defects") or []
        if status not in OK | {"warning"}:
            self._applied = None  # 沒有套用成功（失敗、取消或被擋下都已回到操作前）：不顯示成已套用
        if status == "BLOCKED" and found:
            reason = "；".join(map(service.explain_defect, found))
            mine = [c for c in self.candidates.get(part, []) if png and c.get("png") == png]
            for c in mine:
                c.update(ok=False, reason=reason)
            if not mine and result.get("candidate"):
                self.candidates.setdefault(part, []).append({"label": "這次的結果（被擋下）", "ok": False, "reason": reason,
                                                             "png": result["candidate"]})
        self._part_changed()
        affected = [a.get("name", "") if isinstance(a, dict) else str(a) for a in result.get("affected") or []]
        bare = status == "BLOCKED" and found and all(d.get("kind") == "uncovered" for d in found)
        if (status not in OK | {"warning"} and not bare) or not affected:  # 不擴大會露出空白，正是要問的時候
            return
        names, label = "、".join(service.part_label(a) for a in affected), service.part_label(part)
        text = (f"「{label}」沒有套用，Viewer 與部件維持上一版：只更新它會讓旁邊的 {names} 露出空白。\n\n要連同相鄰部件一起再做一次嗎？"
                if bare else f"已更新「{label}」。\n\n旁邊的 {names} 被它遮住的地方可能也需要重新補圖，這次沒有更動它們。要一併更新嗎？")
        if self._ask("相鄰部件", text, "一併更新相鄰部件", "先不用"):
            self._start("part", run(True), after=lambda r: self._part_changed())

    def _after_check(self, result):
        """品質檢查：每一項以「哪個部位、什麼問題、建議怎麼做」呈現；原始項目只進進階紀錄。"""
        checks = result.get("checks", [])
        for c in checks:
            self._log(f"  {c['name']}：{c['status']} {c.get('detail', '')}".rstrip())
        if "defects" in result:  # 問題部件標記與位置跟著這次的檢查更新
            self.defects, self._checked = list(result["defects"]), True
            self._mark_defects()
            self._show_part_info()
            self._refresh_preview()
        parts = [self.listParts.item(i).text() for i in range(self.listParts.count())]
        items = service.explain_checks(checks, parts)
        untested = sum(c.get("status") == "NOT_TESTED" for c in checks)
        if items:
            count = {s: sum(i["status"] == s for i in items) for s in QUALITY_TEXT}
            head = "、".join(f"{word} {count[s]} 項" for s, word in QUALITY_TEXT.items() if count[s])
            self.labelError.setText(f"{head}（照每一項的建議處理後，再按「品質檢查」）：\n"
                                    + "\n".join(f"・{i['text']}" for i in items)
                                    + (f"\n另有 {untested} 項尚未檢查（不影響預覽與匯出）" if untested else ""))
            self.labelError.setStyleSheet(f"color:{WARN};")
            self.labelError.show()
            mark, state = self.stage_marks["validate"]
            mark.setText("!")
            mark.setStyleSheet(f"color:{WARN};")
            state.setText(QUALITY_TEXT["FAIL" if count["FAIL"] else "BLOCKED"])
            state.setStyleSheet(f"color:{WARN};")

    # ---------- 部件 ----------
    def _selected_part(self):
        item = self.listParts.currentItem()
        return item.text() if item else None

    def _part_defects(self, part):
        return [d for d in self.defects if d.get("part") == part]

    def _mark_defects(self):
        """有缺陷的部件在清單裡加警告圖示與顏色，提示文字是白話說明。"""
        icon = self.style().standardIcon(QtWidgets.QStyle.SP_MessageBoxWarning)
        self.listParts.blockSignals(True)
        for i in range(self.listParts.count()):
            item = self.listParts.item(i)
            found = self._part_defects(item.text())
            item.setIcon(icon if found else QtGui.QIcon())
            item.setForeground(QtGui.QColor("#ffb74d" if found else "#e6e6e6"))
            item.setToolTip("\n".join([service.part_label(item.text()), *map(service.explain_defect, found)]))
        self.listParts.blockSignals(False)

    def _toggle_advanced(self, on):
        self.textAdvanced.setVisible(on)
        self.btnAdvanced.setText("進階資訊 ▾" if on else "進階資訊 ▸")

    def _update_repair_note(self):
        """品質模式與補圖來源各自獨立。"""
        manual = self.comboSource.currentData() == "manual"
        self.labelRepairNote.setText("人工替換：修好的 PNG 會先成為候選，確認後再套用。" if manual else "")
        self.labelRepairNote.setVisible(manual)  # 沒有說明時不佔一行空白

    def _show_part_info(self):
        """選取的部件：白話問題說明、收合的工程資訊、候選清單。"""
        part = self._selected_part()
        self.labelPartName.setText(service.part_label(part) if part else "")
        found = self._part_defects(part) if part else []
        if not part:
            issue = "先在左側部件清單選一個部件"
        elif found:
            issue = ("\n".join(f"・{service.explain_defect(d)}" for d in found) + "\n預覽中的紅框是待優化的位置。"
                     "\n建議：按「重新拆圖」再做一次；仍不理想時，記下這個部件交給美術補畫。")
        else:
            issue = "上次品質檢查沒有發現這個部件的問題。" if self.defects or self._checked else "還沒有這個部件的品質檢查結果，按「品質檢查」。"
        self.labelPartIssue.setText(issue)
        self.textAdvanced.setPlainText("\n".join(json.dumps(d, ensure_ascii=False) for d in found))
        self.listCandidates.blockSignals(True)
        self.listCandidates.clear()
        if part and self.workdir:
            for c in self.candidates.get(part, []) + service.part_candidates(self.workdir, part):
                state = "可以套用" if c["ok"] and c.get("png") else "已通過" if c["ok"] else f"待優化：{c['reason']}"
                item = QtWidgets.QListWidgetItem(f"{c['label']}\n{state}")
                if c.get("png"):
                    item.setIcon(QtGui.QIcon(str(c["png"])))
                item.setToolTip(state)
                item.setData(Qt.UserRole, c)
                self.listCandidates.addItem(item)
        self.listCandidates.blockSignals(False)
        self._show_candidate()

    def _show_candidate(self):
        """前後比較：之前＝目前的部件圖層，之後＝選取的候選（或剛套用的新版）。"""
        part = self._selected_part()
        img, _ = service.part_image(self.workdir, part) if part and self.workdir else (None, (0, 0))
        item = self.listCandidates.currentItem()
        c = item.data(Qt.UserRole) if item else None
        if c is None and self._applied and self._applied[0] == part:  # 剛套用：之前＝套用前，之後＝現在
            self.previewBefore.set_image(self._applied[1], "沒有圖層")
            self.previewAfter.set_image(_qimage(img), "沒有圖層")
            self.labelCandidate.setText("已套用；Viewer 已更新。")
        else:
            self.previewBefore.set_image(_qimage(img), "沒有圖層")
            self.previewAfter.set_image(c.get("png") if c else None, "這個候選沒有圖檔" if c else "選一個候選")
            empty = "這個部件沒有自動補圖的紀錄。" if part and not self.listCandidates.count() else ""
            self.labelCandidate.setText(empty if c is None else
                                        f"待優化：{c['reason']}（不能套用）" if not c["ok"] else
                                        "可以套用" if c.get("png") else "自動補圖的紀錄，沒有可以套用的圖檔")
        self._update_enabled()

    def _candidate(self):
        item = self.listCandidates.currentItem()
        return item.data(Qt.UserRole) if item else None

    def resplit_part(self):
        part = self._selected_part()
        if part:
            self._part_work(service.resplit_part, part)

    def repair_part(self):
        part, source = self._selected_part(), self.comboSource.currentData()
        if not part:
            return
        if source == "local":
            self._part_work(service.repair_part, part)
        else:
            pngs, _ = QtWidgets.QFileDialog.getOpenFileNames(self, f"選擇取代「{service.part_label(part)}」的 PNG", "", "PNG (*.png)")
            for png in pngs:
                ok, why = service.check_candidate(self.workdir, part, png)
                self.candidates.setdefault(part, []).append(
                    {"label": f"人工替換：{Path(png).name}", "ok": ok, "reason": why, "png": png})
            if pngs:
                self._show_part_info()
                self.listCandidates.setCurrentRow(len(self.candidates[part]) - 1)

    def apply_candidate(self):
        part, c = self._selected_part(), self._candidate()
        if not part or not c or not c["ok"] or not c.get("png"):  # 未通過的候選不能套用
            return
        img, _ = service.part_image(self.workdir, part)
        self._applied = (part, _qimage(img))
        self._part_work(service.replace_part, part, png=c["png"])

    def _part_work(self, call, part, **kw):
        """局部操作（重新拆圖、重新補圖、套用候選）：只改這個部件；品質模式傳給核心。"""
        wd, quality = self.workdir, self.comboQuality.currentData()

        def run(expand):
            return lambda p, c: call(wd, part, progress=p, cancelled=c, expand=expand, quality=quality, **kw)
        self._start("part", run(False), after=lambda r: self._after_part(r, part, run, kw.get("png")))

    def _on_part_selected(self):
        self._show_part_info()
        self._load_mesh()
        if self.btnShowSource.isChecked():
            self.btnShowLayers.setChecked(True)  # 標示部件只在合成或單一部件裡有意義
        else:
            self._refresh_preview()

    def _on_part_toggled(self, item):
        if item.checkState() == Qt.Checked:
            self.hidden_parts.discard(item.text())
        else:
            self.hidden_parts.add(item.text())
        if self.btnShowLayers.isChecked():
            self._refresh_preview()
        else:
            self.btnShowLayers.setChecked(True)

    # ---------- 其他 ----------
    def _log(self, text):
        if text:
            self.textLog.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {text}")

    def _toggle_log(self, on):
        self.textLog.setVisible(on)
        self.btnLog.setText("進階紀錄 ▾" if on else "進階紀錄 ▸")

    def _pick_image(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "匯入角色圖片", "", "角色圖片 (*.png *.jpg *.jpeg)")
        if path:
            self.import_image(path)

    def _pick_project(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "開啟既有專案（角色工作目錄）")
        if path:
            self.open_project(path)

    def _open_recent(self, index):
        path = self.comboRecent.itemData(index)
        self.comboRecent.setCurrentIndex(0)
        if path:
            self.open_project(path)

    def _show_out_root(self):
        self.btnOutput.setToolTip(f"新專案的輸出位置：{self.out_root}（按這裡改選）")

    def _pick_out_root(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "選擇新專案的輸出位置", self.out_root or "")
        if path:
            self.out_root = service.out_root(path)
            self._show_out_root()
            self.statusBar().showMessage(f"新專案會建在 {self.out_root}", 10000)

    def _open_output(self):
        target = Path(self.workdir or self.out_root)
        if self.workdir and (target / "deliver").is_dir():  # 使用者只需要交付內容，工作目錄的中間檔留給續跑與修改
            target = target / "deliver"
        if target.is_dir():
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(target)))
        else:
            self.statusBar().showMessage(f"還沒有輸出資料夾：{target}", 10000)

    def open_env(self):
        dlg = EnvDialog(self, self.agent_info)
        dlg.exec()
        self._set_agent(dlg.found())

    def open_provider(self):
        dlg = ProviderDialog(self, self.agent_info)
        dlg.exec()
        self.ai = service.provider_settings()
        self._set_agent(dlg.found())

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        path = Path(urls[0])
        if path.is_dir():
            self.open_project(path)
        elif path.suffix.lower() in IMAGE_SUFFIXES:
            self.import_image(path)
        else:
            self.statusBar().showMessage("只接受 PNG／JPG 角色圖片或角色專案資料夾", 10000)

    automated = False  # --selftest／--screenshot：關閉時不跳對話框

    def closeEvent(self, event):
        if self.job is not None and self.job.isRunning() and not self.automated:
            ans = QtWidgets.QMessageBox.question(
                self, "工作進行中", "工作進行中，關閉後會在目前的步驟做完時停下，專案回到操作前。確定要關閉嗎？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if ans != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
            self.hide()  # AI 分析中的外部程式無法中途停止：先隱藏視窗再等它結束，不讓視窗停在「沒有回應」
        for job in (self.job, getattr(self, "_detector", None), getattr(self, "_env_job", None)):
            if job is not None:
                job.cancel()
                job.wait()
        if not self.automated:  # 驗收用的自動執行不改使用者的版面
            service.save_window_layout({"version": LAYOUT_VERSION, **{s.objectName(): s.sizes() for s in self.splits}})
        super().closeEvent(event)

    def _restore_layout(self):
        """上次關閉時各分隔條兩側的大小。存大小而不存 saveState()：Qt 會接受只有開頭對的 saveState 並改掉版面（實測），
        大小清單可以完整檢查。設定檔是外部資料：版本不合或內容不對的就用預設版面。"""
        saved = service.window_layout()
        if saved.get("version") != LAYOUT_VERSION:
            return
        for s in self.splits:
            sizes = saved.get(s.objectName())
            if (isinstance(sizes, list) and len(sizes) == s.count()
                    and all(isinstance(v, int) and not isinstance(v, bool) and 0 < v < 100000 for v in sizes)):
                s.setSizes(sizes)


def _environment():
    """service.environment() 讀設定檔與外部工具；任何錯誤都轉成一列「環境檢查失敗」，不讓視窗開不起來。"""
    try:
        return list(service.environment())
    except Exception as exc:  # noqa: BLE001
        return [{"name": "環境檢查", "status": "FAIL", "detail": f"無法完成檢查：{exc}", "fix": "按「重新檢查」再試一次"}]


def _needs_setup(env):
    return any(i.get("name") in ESSENTIAL | {"環境檢查"} and i.get("status") != "PASS" for i in env)


SELFTEST_DESKTOP = "c2s_selftest"  # 自動化（win.automated）開的 Viewer 只在這個隔離桌面，不搶使用者前景


def selftest(win, workdir, out):
    """驗收用：走 UI 的同一條路徑（按鈕、滑桿、工作佇列）開啟專案→開 Viewer→Happy 幅度 130%→確認尚未開放的按鈕已鎖住→匯出，逐步寫 JSON。"""
    app = QtWidgets.QApplication.instance()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rec = {"exe": sys.executable, "frozen": bool(getattr(sys, "frozen", False)), "pid": os.getpid(), "workdir": str(workdir),
           "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": []}

    def save():
        (out / "selftest.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")

    def wait(cond, timeout):
        end = time.time() + timeout
        while time.time() < end:
            app.processEvents()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def run(click, timeout=300):
        click()
        wait(lambda: win.job is not None or win.pending or win.debounce.isActive(), 10)
        ok = wait(lambda: win.job is None and not win.pending and not win.debounce.isActive(), timeout)
        return win.labelResult.text() if ok else "逾時"

    def step(name, fn):
        t0 = time.time()
        try:
            r = fn()
        except Exception as e:  # noqa: BLE001 — 記錄後繼續
            r = {"result": "FAIL", "error": f"{type(e).__name__}: {e}"}
        r.setdefault("result", "FAIL")
        rec["steps"].append({"step": name, "seconds": round(time.time() - t0, 2), **r})
        save()
        return r

    def parent_of(pid):
        q = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').ParentProcessId"],
                           capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int(q.stdout.strip() or 0)

    def s_open():
        win.open_project(str(workdir))
        return {"result": "PASS" if win.workdir and win.listParts.count() else "FAIL", "parts": win.listParts.count()}

    def s_viewer():
        label = run(win.btnViewer.click, 120)
        st = service.viewer_status(workdir)
        rec["viewer_pid"] = st["pid"]
        parent = parent_of(st["pid"]) if st["pid"] else None
        ok = st["desktop"] == SELFTEST_DESKTOP and parent == os.getpid()
        return {"result": "PASS" if ok else "FAIL", "label": label, "viewer_pid": st["pid"], "viewer_desktop": st["desktop"],
                "viewer_parent_pid": parent, "app_pid": os.getpid()}

    def s_energy():
        win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
        s = win.sliders["energy"]

        def go():
            s.setSliderDown(True)
            s.setValue(130)
            s.setSliderDown(False)
            win.btnApply.click()
        label = run(go)
        params = service.get_params(workdir)["happy"]
        st = service.viewer_status(workdir)
        ok = label == "成功" and params["energy"] == 1.3 and st["pid"] == rec.get("viewer_pid")
        return {"result": "PASS" if ok else "FAIL", "label": label, "energy": params["energy"], "viewer_pid": st["pid"],
                "error": None if ok else win.labelError.text()}

    def s_locked():
        """版本還原等尚未開放：確認按鈕停用且有說明，不去按它。"""
        bad = [n for n, tip in LOCKED.items() if win.findChild(QtWidgets.QWidget, n).isEnabled()
               or win.findChild(QtWidgets.QWidget, n).toolTip() != tip]
        return {"result": "FAIL" if bad else "PASS", "still_enabled_or_no_hint": bad}

    def s_export():
        dest = out / "exported"
        orig = QtWidgets.QFileDialog.getExistingDirectory
        QtWidgets.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(dest))
        try:
            label = run(win.btnExport.click)
        finally:
            QtWidgets.QFileDialog.getExistingDirectory = orig
        root = dest / Path(workdir).name
        ver = json.loads((root / "spine" / "character.json").read_text(encoding="utf-8"))["skeleton"].get("spine")
        same = (root / "spine" / "character.json").read_bytes() == (Path(workdir) / "spine" / "character.json").read_bytes()
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        ok = label == "成功" and ver == "3.8.99" and same and "spine/character.atlas" in files
        return {"result": "PASS" if ok else "FAIL", "label": label, "spine": ver, "json_matches_workdir": same,
                "files": len(files), "path": str(root)}

    for name, fn in (("開啟專案", s_open), ("開啟 Viewer", s_viewer), ("Happy 幅度 130%", s_energy),
                     ("版本還原尚未開放", s_locked), ("匯出", s_export)):
        step(name, fn)
    win.grab().save(str(out / "selftest.png"))
    st = service.viewer_status(workdir)
    rec["viewer_pid_unchanged"] = all(s.get("viewer_pid") in (None, rec.get("viewer_pid")) for s in rec["steps"])
    # 只結束紀錄確認是自己開在 selftest 桌面的 Viewer；使用者自己開的（紀錄是使用者桌面那一筆）絕不碰
    if st["desktop"] == SELFTEST_DESKTOP and st["pid"]:
        subprocess.run(["taskkill", "/PID", str(st["pid"]), "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rec["viewer_close"] = "ended_selftest_viewer"
    else:
        rec["viewer_close"] = "left_alone"
    rec["result"] = "PASS" if all(s["result"] == "PASS" for s in rec["steps"]) and rec["viewer_pid_unchanged"] else "FAIL"
    rec["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    save()
    return 0 if rec["result"] == "PASS" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="character_to_spine_assistant")
    parser.add_argument("--open", dest="open_dir", help="啟動後開啟這個角色工作目錄")
    parser.add_argument("--screenshot", help="開啟後把整個視窗存成這張 PNG 並結束（驗收用）")
    parser.add_argument("--selftest", help="驗收用：對這個工作目錄跑 開啟→Viewer→調幅度→確認鎖住的按鈕→匯出，結果寫到 --out 後結束")
    parser.add_argument("--out", help="--selftest 的結果資料夾")
    args = parser.parse_args(argv)
    QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    first_run = not _recent_workdirs()
    win = MainWindow()
    avail = win.screen().availableGeometry()  # 1080p＋150% 只剩約 1280×670：最小尺寸跟著螢幕縮，內容由捲動區吸收
    win.setMinimumSize(min(1100, avail.width()), min(720, avail.height() - 40))
    win.resize(min(1440, avail.width()), min(900, avail.height() - 40))
    if args.selftest or args.screenshot:  # 驗收用：不搶焦點、不蓋住使用者的視窗；有第二螢幕就放過去，否則最小化
        win.automated = True
        win.setAttribute(Qt.WA_ShowWithoutActivating)
        other = [sc for sc in QtGui.QGuiApplication.screens() if sc != QtGui.QGuiApplication.primaryScreen()]
        if other:
            win.move(other[0].availableGeometry().topLeft())
        else:
            win.setWindowState(Qt.WindowMinimized)
    win.show()
    if args.selftest:
        code = selftest(win, Path(args.selftest).resolve(), args.out or ".")
        win.close()
        return code
    if args.open_dir:
        win.open_project(args.open_dir)
    if args.screenshot:
        def shoot():
            win.grab().save(args.screenshot)
            win.close()
            app.quit()
        QtCore.QTimer.singleShot(1500, shoot)
    # 環境檢查（也會套用使用者指定的工具路徑）在背景跑，視窗先出現；首次啟動或環境有缺時自動開一次環境設定
    win._env_job = Job("env", lambda p, c: {"env": _environment()}, win)
    if not args.screenshot:
        win._env_job.done.connect(lambda r: (first_run or _needs_setup(r["env"])) and win.open_env())
    win._env_job.start()
    return app.exec()
