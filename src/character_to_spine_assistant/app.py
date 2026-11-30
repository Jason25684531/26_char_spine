"""Character-to-Spine Assistant 的 PySide6 介面：只做版面、訊號與背景執行緒，運算一律交給 service／agent（介面見 API.md）。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, Signal

from . import agent, service

DEBOUNCE_MS = 400
OK = {"ok", "PASS", "unchanged"}
ANIM_LABELS = {"idle": "Idle", "happy": "Happy", "walk": "Walk", "shake": "Shake"}
AGENT_NAMES = {"claude": "Claude Code", "codex": "Codex"}
STAGE_ACTIONS = [("analyze", "自動拆圖"), ("prepare", "自動補圖"), ("rig", "建立骨架"),
                 ("animate", "建立基礎動畫"), ("validate", "品質檢查")]
ESSENTIAL = {"Python", "套件", "Java", "Skeleton Viewer", "輸出位置"}  # 缺了就無法生成或預覽；其餘（GPU、Spine 編輯器）可選
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
# 只有逐階段檢查 cancelled 的工作可以取消；一鍵生成（pipeline.run 一次呼叫）開始後不能中途停
CANCELLABLE = {"animate", "part", "prompt", "agent-generate"}
CANCEL_TIP = "調整參數、局部補圖：目前階段跑完就停，Viewer 保留上一版。一鍵生成開始後無法中途取消。"
KIND_TEXT = {"viewer": "開啟 Skeleton Viewer", "check": "品質檢查", "restore": "版本還原", "export": "匯出角色資產",
             "part": "局部補圖", "animate": "重算動畫並同步", "generate": "一鍵生成", "agent-generate": "Agent 分析並生成",
             "prompt": "需求轉參數", "install": "下載並安裝"}
STAGE_TEXT = {"analyze": "分析圖片", "prepare": "拆圖與補圖", "rig": "建立骨架", "animate": "建立動畫", "expose": "計算露出範圍",
              "export": "輸出 Spine 3.8", "validate": "驗證"}
STATUS_TEXT = {"ok": "成功", "PASS": "成功", "unchanged": "成功（沒有變更）", "FAIL": "失敗", "BLOCKED": "無法執行",
               "needs_input": "需要補資料", "cancelled": "已取消", "warning": "完成，但有提醒"}

QSS = """
* { color: #e6e6e6; }
QMainWindow, QDialog, QWidget#central { background: #1f1f1f; }
QFrame#panel { background: #262626; border: 1px solid #3a3a3a; border-radius: 10px; }
QLabel#title { font-size: 13pt; font-weight: 600; }
QLabel#section { font-weight: 600; color: #d6d6d6; }
QLabel#hint, QLabel#muted { color: #9a9a9a; }
QLabel#labelError { color: #ff8a80; }
QPushButton, QToolButton, QComboBox, QLineEdit {
  background: #262626; border: 1px solid #3a3a3a; border-radius: 6px; padding: 5px 10px; }
QPushButton:hover, QToolButton:hover, QComboBox:hover { border-color: #5a6b85; }
QPushButton:disabled, QToolButton:disabled, QLineEdit:disabled, QComboBox:disabled { color: #6a6a6a; border-color: #303030; }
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


class PreviewLabel(QtWidgets.QLabel):
    """等比例縮放的圖片預覽（QImage 或檔案路徑）。"""

    def __init__(self):
        super().__init__(objectName="labelPreview")
        self._pix = QtGui.QPixmap()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(140, 140)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        self.setStyleSheet("background:#151515; border-radius:8px; color:#8a8a8a;")

    def set_image(self, image, empty_text):
        if isinstance(image, QtGui.QImage):
            self._pix = QtGui.QPixmap.fromImage(image)
        else:
            self._pix = QtGui.QPixmap(str(image)) if image else QtGui.QPixmap()
        if self._pix.isNull():
            self.clear()
            self.setText(empty_text)
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        if not self._pix.isNull():
            self.setPixmap(self._pix.scaled(self.size() - QtCore.QSize(16, 16), Qt.KeepAspectRatio, Qt.SmoothTransformation))


class Job(QtCore.QThread):
    """背景工作：fn(progress, cancelled) -> dict。取消＝設旗標，service 在下一階段開始前檢查。"""

    progressed = Signal(str, float, str)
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

    def _progress(self, stage, fraction=None, message=""):
        self.progressed.emit(str(stage), -1.0 if fraction is None else float(fraction), str(message or ""))

    def run(self):
        text = KIND_TEXT.get(self.kind)
        if text:  # 每個工作至少回報開始與結束，進度區不會是空的
            self._progress(self.kind, None, f"{text}：開始")
        try:
            result = self.fn(self._progress, self.cancelled) or {}
        except Exception as exc:  # noqa: BLE001 — service 不丟例外；這裡只防 UI 自己組的流程出錯時介面卡死
            result = {"status": "FAIL", "message": f"{type(exc).__name__}: {exc}", "next": "查看執行紀錄後再試一次"}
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


def _pick_agent(found):
    """detect() 的結果 → (key, info) 或 (None, None)；Claude Code 優先。"""
    for key in agent.AGENTS:
        info = (found or {}).get(key, {})
        if info.get("available"):
            return key, info
    return None, None


NO_AGENT_HELP = ("找不到可用的 Claude Code 或 Codex。請先安裝並登入 Claude Code（或 Codex），再回到這裡按「重新檢查」。"
                 "已有 parts.json 的專案不需要 Agent，所有功能照常可用。")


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
            text = item.get("detail") or ""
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
        key, info = _pick_agent(self._found)
        if key:
            lines = [f"可用：{AGENT_NAMES[key]}（{info.get('version') or info.get('path')}）。新圖片的部件分析會交給它在本機執行，執行前會先徵求同意。"]
        else:
            lines = [NO_AGENT_HELP]
        lines += [f"・{AGENT_NAMES[k]}：{v.get('detail', '')}" for k, v in (self._found or {}).items()]
        self.labelAgent.setText("\n".join(lines))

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

    def _on_progress(self, stage, fraction, message):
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
        self.pending = {}  # (motion, name) -> value；工作進行中再調整只保留最後一次
        self.out_root = service.out_root()  # 新專案的輸出位置；None＝./output
        self.stage_poll = QtCore.QTimer(self, interval=1000)  # 一鍵生成沒有階段回呼：每秒看哪些階段的產物已更新
        self.stage_poll.timeout.connect(self._poll_stages)
        self.hidden_parts = set()
        self.debounce = QtCore.QTimer(self, singleShot=True, interval=DEBOUNCE_MS)
        self.debounce.timeout.connect(self._flush_params)
        self._build()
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
        split = QtWidgets.QSplitter(Qt.Horizontal, objectName="splitMain")
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_left())
        split.addWidget(self._build_right())
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 5)
        root.addWidget(split, 1)
        root.addWidget(self._build_status())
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
        self.btnFolder.setToolTip("在檔案總管開啟目前專案的資料夾")
        self.btnEnv = QtWidgets.QPushButton("環境設定", objectName="btnEnv")
        self._show_out_root()
        for w in (self.btnImport, self.btnOpen, self.comboRecent, self.btnOutput, self.btnFolder, self.btnEnv):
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
        return panel

    def _build_left(self):
        panel, lay = _panel()
        head = QtWidgets.QHBoxLayout()
        head.addWidget(_label("角色預覽", "section"))
        head.addStretch(1)
        self.btnShowSource = QtWidgets.QToolButton(text="原圖", objectName="btnShowSource", checkable=True, checked=True)
        self.btnShowLayers = QtWidgets.QToolButton(text="分層結果", objectName="btnShowLayers", checkable=True)
        group = QtWidgets.QButtonGroup(panel)
        for b in (self.btnShowSource, self.btnShowLayers):
            group.addButton(b)
            head.addWidget(b)
        self.btnShowLayers.toggled.connect(lambda _on: self._refresh_preview())
        lay.addLayout(head)
        self.preview = PreviewLabel()
        lay.addWidget(self.preview, 4)
        lay.addWidget(_label("素材預覽；實際動畫在 Skeleton Viewer 播放", "hint", wrap=True))
        lay.addWidget(_label("部件（取消勾選＝在預覽中隱藏；選取＝標示該部件）", "section", wrap=True))
        self.listParts = QtWidgets.QListWidget(objectName="listParts")
        self.listParts.setMinimumHeight(60)
        self.listParts.currentItemChanged.connect(lambda *_: self._on_part_selected())
        self.listParts.itemChanged.connect(self._on_part_toggled)
        lay.addWidget(self.listParts, 2)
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
        self.sliders, self.value_labels = {}, {}
        self.labelSpeedNote = _label("", "labelSpeedNote", wrap=True)
        self.labelSpeedNote.setStyleSheet("color:#ffb74d;")
        self.labelSpeedNote.hide()
        for r, key in enumerate(("energy", "speed", "hair", "body")):  # 與參考圖相同的順序
            spec = service.PARAMS[key]
            s = QtWidgets.QSlider(Qt.Horizontal, objectName=f"slider{_cap(key)}")
            s.setRange(round(spec["min"] * 100), round(spec["max"] * 100))
            s.setPageStep(10)
            value = _label("", f"labelValue{_cap(key)}")
            value.setMinimumWidth(value.fontMetrics().horizontalAdvance("250%") + 8)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            reset = QtWidgets.QPushButton("重設", objectName=f"btnReset{_cap(key)}")
            reset.setToolTip(f"移除這段動畫的{spec['label']}覆寫，回到預設 {round(spec['default'] * 100)}%")
            s.valueChanged.connect(lambda v, lab=value: lab.setText(f"{v}%"))
            if key == "speed":
                s.valueChanged.connect(lambda _v: self._update_speed_note())
            s.sliderReleased.connect(lambda k=key: self._queue_param(k, self.sliders[k].value() / 100))
            s.actionTriggered.connect(lambda action, k=key: self._on_slider_action(k, action))
            reset.clicked.connect(lambda _=False, k=key: self._queue_param(k, None))
            grid.addWidget(_label(spec["label"]), r, 0)
            grid.addWidget(s, r, 1)
            grid.addWidget(value, r, 2)
            grid.addWidget(reset, r, 3)
            self.sliders[key] = s
            self.value_labels[key] = value
        lay.addLayout(grid)
        lay.addWidget(self.labelSpeedNote)
        lay.addWidget(_label("滑桿放開後自動重算並同步到 Viewer；範圍：幅度／頭髮／身體 0～250%，速度 50～200%。", "hint", wrap=True))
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

    def _build_actions(self):
        panel, lay = _panel()
        grid = QtWidgets.QGridLayout()
        self.btnViewer = QtWidgets.QPushButton("開啟 Viewer", objectName="btnViewer")
        self.btnSync = QtWidgets.QPushButton("即時同步", objectName="btnSync")
        self.btnSync.setToolTip("依目前參數重算動畫並同步到 Skeleton Viewer")
        self.btnPart = QtWidgets.QPushButton("局部補圖", objectName="btnPart")
        self.btnPart.setToolTip("先在左側部件清單選一個部件，再選一張修好的 PNG 取代它")
        self.btnCheck = QtWidgets.QPushButton("品質檢查", objectName="btnCheck")
        self.btnRestore = QtWidgets.QPushButton("版本還原", objectName="btnRestore")
        self.btnRestore.setToolTip("Viewer 與參數回到上一個發佈版本")
        self.btnExport = QtWidgets.QPushButton("匯出角色資產", objectName="btnExport")
        self.btnExport.setToolTip("Spine 3.8.99 JSON、Atlas、貼圖頁、分層 PNG 與驗證報告")
        self.action_buttons = (self.btnViewer, self.btnSync, self.btnPart, self.btnCheck, self.btnRestore, self.btnExport)
        for i, b in enumerate(self.action_buttons):
            grid.addWidget(b, i // 3, i % 3)
        lay.addLayout(grid)
        row = QtWidgets.QHBoxLayout()
        self.btnGenerate = QtWidgets.QPushButton("一鍵生成角色", objectName="btnGenerate")
        self.btnCancel = QtWidgets.QPushButton("取消", objectName="btnCancel")
        self.btnCancel.setToolTip(CANCEL_TIP)
        row.addWidget(self.btnGenerate, 1)
        row.addWidget(self.btnCancel)
        lay.addLayout(row)
        self.btnGenerate.clicked.connect(self.generate)
        self.btnCancel.clicked.connect(self.cancel_job)
        self.btnViewer.clicked.connect(lambda: self._start("viewer", lambda p, c: service.viewer_open(self.workdir)))
        self.btnSync.clicked.connect(self.apply_now)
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
        self.labelStatus.setMinimumWidth(120)
        row.addWidget(self.labelStatus, 2)
        self.progress = QtWidgets.QProgressBar(objectName="progressJob")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(12)
        row.addWidget(self.progress, 3)
        self.labelResult = _label("", "labelResult")
        self.labelResult.setMinimumWidth(110)
        row.addWidget(self.labelResult)
        lay.addLayout(row)
        row2 = QtWidgets.QHBoxLayout()
        self.labelViewer = _label("Viewer：未開啟", "labelViewer")
        self.labelSync = _label("最後同步：—", "labelSync")
        self.labelReload = _label("重新載入方式：—", "labelReload")
        for w in (self.labelViewer, self.labelSync, self.labelReload):
            row2.addWidget(w)
            row2.addSpacing(18)
        row2.addStretch(1)
        self.btnLog = QtWidgets.QToolButton(text="執行紀錄 ▸", objectName="btnLog", checkable=True)
        self.btnLog.toggled.connect(self._toggle_log)
        row2.addWidget(self.btnLog)
        lay.addLayout(row2)
        self.labelError = _label("", "labelError", wrap=True)
        self.labelError.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.labelError.hide()
        lay.addWidget(self.labelError)
        self.textLog = QtWidgets.QPlainTextEdit(objectName="textLog", readOnly=True)
        self.textLog.setMaximumBlockCount(2000)
        self.textLog.setFixedHeight(100)
        self.textLog.hide()
        lay.addWidget(self.textLog)
        return panel

    # ---------- Agent ----------
    def _detect_agent(self):
        self._detector = Job("detect", lambda p, c: {"found": agent.detect()}, self)
        self._detector.done.connect(lambda r: self._set_agent(r["found"]))
        self._detector.start()

    def _set_agent(self, found):
        self.agent_info = found or {}
        key, info = _pick_agent(self.agent_info)
        self.labelPromptHint.setText(f"由本機的 {AGENT_NAMES[key]} 把描述換成動畫參數，完成後自動同步。" if key else
                                     "需求輸入暫不可用：本機沒有可用的 Claude Code／Codex（到「環境設定」看安裝與登入說明）。滑桿調整不受影響。")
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
        self.workdir = info.get("workdir")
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
            self.listParts.addItem(item)
            if name == current:
                self.listParts.setCurrentItem(item)
        self.listParts.blockSignals(False)
        motions = info.get("motions") or ["idle", "happy"]  # 新專案還沒有動畫：預設 Idle＋Happy（實測新專案只勾 Idle）
        for key, b in self.anim_buttons.items():
            b.setChecked(key == "idle" or key in motions)
        self.params = info.get("params", {})
        target = self.comboAnim.currentData()
        self.comboAnim.blockSignals(True)
        self.comboAnim.clear()
        for key in self.params:
            self.comboAnim.addItem(ANIM_LABELS.get(key, key), key)
        idx = self.comboAnim.findData(target if target in self.params else "happy")
        self.comboAnim.setCurrentIndex(max(idx, 0))
        self.comboAnim.blockSignals(False)
        self._load_params()
        self._refresh_stages(info.get("stages"))
        self._refresh_preview()
        self._show_viewer(info.get("viewer") or {})

    def _refresh_stages(self, stages=None):
        if stages is None:
            stages = service.stages(self.workdir) if self.workdir else {}
        for key, (mark, state) in self.stage_marks.items():
            done = bool(stages.get(key))
            mark.setText("✔" if done else "○")
            mark.setStyleSheet(f"color:{'#8fd18f' if done else '#8a8a8a'};")
            state.setText("已完成" if done else "未完成")
            state.setStyleSheet(f"color:{'#8fd18f' if done else '#9a9a9a'};")
        self._update_enabled()

    def _refresh_preview(self):
        if not self.workdir:
            self.preview.set_image(None, "尚未開啟角色\n拖入 PNG／JPG 或專案資料夾")
            return
        if self.btnShowLayers.isChecked():
            item = self.listParts.currentItem()
            img = service.layer_preview(self.workdir, hidden=tuple(self.hidden_parts), highlight=item.text() if item else None)
            qimg = None
            if img is not None:
                data = img.tobytes("raw", "RGBA")
                qimg = QtGui.QImage(data, img.width, img.height, img.width * 4, QtGui.QImage.Format_RGBA8888).copy()
            self.preview.set_image(qimg, "還沒有分層結果\n按「一鍵生成角色」產生")
        else:
            self.preview.set_image(self.image, "找不到原圖")

    def _show_viewer(self, info):
        running = info.get("running")
        self.labelViewer.setText("Viewer：執行中" if running else "Viewer：未開啟")
        self.labelViewer.setToolTip(f"PID {info.get('pid')}" if running else "")  # pid 只放提示與執行紀錄
        self.labelSync.setText(f"最後同步：{info.get('last_sync') or '—'}")
        self.labelReload.setText("重新載入方式：" + {"hot": "熱更新", "none": "無"}.get(info.get("reload"), "—"))

    def _load_params(self):
        motion = self.comboAnim.currentData()
        values = self.params.get(motion, {})
        for key, s in self.sliders.items():
            s.blockSignals(True)
            s.setValue(round(values.get(key, service.PARAMS[key]["default"]) * 100))
            s.blockSignals(False)
            self.value_labels[key].setText(f"{s.value()}%")
            s.setEnabled(motion is not None)
        self._update_speed_note()

    def _update_speed_note(self):
        """速度會讓動畫短於品質檢查下限時提示（下限由 service 從 validator 取得）。"""
        note = service.speed_note(self.workdir, self.comboAnim.currentData(), self.sliders["speed"].value() / 100) \
            if getattr(self, "workdir", None) else ""
        self.labelSpeedNote.setText(note)
        self.labelSpeedNote.setVisible(bool(note))

    def _after_apply(self, result):
        """重算失敗時 service 已把參數還原成 Viewer 顯示的那一版：滑桿跟著回去。"""
        if "params" in result:
            self.params = result["params"]
            self._load_params()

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
        can_cancel = busy and self.job.kind in CANCELLABLE
        self.btnCancel.setEnabled(can_cancel)
        self.btnCancel.setToolTip(CANCEL_TIP if not busy or can_cancel else
                                  "這個工作開始後無法中途停止（一鍵生成的核心流程是一次呼叫），請等它完成；Viewer 在同步前仍顯示上一版")
        for b in (self.btnImport, self.btnOpen, self.comboRecent):
            b.setEnabled(not busy)
        available = _pick_agent(self.agent_info)[0] is not None
        self.editPrompt.setEnabled(available and has)
        self.btnPrompt.setEnabled(available and has and not busy)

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
        self.labelResult.setText("進行中…")
        self.labelResult.setStyleSheet("color:#c9d1de;")
        self.labelStatus.setText(KIND_TEXT.get(kind, kind))
        self.progress.setRange(0, 0)
        if kind in ("generate", "agent-generate"):
            self._poll_t0 = time.time()
            self.stage_poll.start()
        self._log(f"開始：{kind}")
        self._update_enabled()
        self.job.start()
        return True

    def _on_progress(self, stage, fraction, message):
        self.labelStatus.setText(message or stage)
        if fraction >= 0:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(fraction * 100))
        self._log(f"{stage}：{message}" if message else stage)

    def _poll_stages(self):
        """產物修改時間晚於工作開始的階段＝這次已完成；第一個未完成的就是目前階段。"""
        if not self.workdir:
            return
        wd = Path(self.workdir)
        done = [s for s in service.STAGES
                if (wd / service.OUTPUTS[s]).exists() and (wd / service.OUTPUTS[s]).stat().st_mtime >= self._poll_t0 - 1]
        current = next((s for s in service.STAGES if s not in done), None)
        self.labelStatus.setText(f"一鍵生成：{STAGE_TEXT[current]}（已完成 {len(done)}/{len(service.STAGES)} 階段）"
                                 if current else "一鍵生成：同步到 Viewer")
        self.progress.setRange(0, 100)
        self.progress.setValue(int(len(done) / len(service.STAGES) * 95))

    def _on_done(self, result, after):
        self.stage_poll.stop()
        self.job.wait()
        self.job = None
        self.progress.setRange(0, 100)
        self.progress.setValue(100 if _ok(result) else 0)
        self.labelStatus.setText("就緒")
        self._show_result(result)
        for name, step in (result.get("steps") or {}).items():
            if isinstance(step, dict):
                self._log(f"  {name}：{step.get('status', '')} {step.get('detail') or step.get('message') or ''}".rstrip())
        if result.get("detail") and not _ok(result):
            self._log(str(result["detail"]))
        if self.workdir:
            self._refresh_stages()
            self._show_viewer(service.viewer_status(self.workdir))
        if after:
            after(result)
        self._update_enabled()
        if self.pending and not self.debounce.isActive() and self.job is None:
            self._flush_params()

    def _show_result(self, result):
        status = result.get("status", "FAIL")
        ok = status in OK
        self.labelResult.setText(STATUS_TEXT.get(status, status))
        self.labelResult.setStyleSheet(f"color:{'#8fd18f' if ok else '#ffb74d' if status == 'cancelled' else '#ff8a80'}; font-weight:600;")
        message = result.get("message", "")
        self._log(f"{STATUS_TEXT.get(status, status)}：{message}")
        if ok:
            self.labelError.hide()
            self.statusBar().showMessage(message, 10000)
        else:
            nxt = result.get("next")
            self.labelError.setText(f"原因：{message}" + (f"\n下一步：{nxt}" if nxt else ""))
            self.labelError.show()

    def cancel_job(self):
        if self.job is not None and self.job.kind in CANCELLABLE:
            self.job.cancel()
            self._log("已要求取消：目前階段跑完就停，Viewer 保留上一版")
            self.labelStatus.setText("取消中（目前階段跑完就停）")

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

    def _ask_agent(self):
        key, _info = _pick_agent(self.agent_info)
        if key is None:
            self._show_result({"status": "needs_input",
                               "message": "這張新圖片還沒有部件設定（parts.json），而本機沒有可用的 Claude Code 或 Codex 可以分析它。",
                               "next": "安裝並登入 Claude Code 或 Codex（見「環境設定」），或把既有的 <圖片>.parts.json 放在圖片旁，再按一鍵生成。"})
            return
        if not self.image:
            self._show_result({"status": "needs_input", "message": "找不到這個專案的原圖，無法交給 Agent 分析。",
                               "next": "用「匯入角色圖片」重新選擇這張圖。"})
            return
        name = AGENT_NAMES[key]
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Question, "交給本機 Agent 分析",
                                    f"這張圖片還沒有部件設定（parts.json）。\n\n圖片會交給本機的 {name} 分析，由它寫出 parts.json；"
                                    "不會交給雲端生圖服務。\n\n要繼續嗎？", parent=self)
        box.setObjectName("dialogAgentConsent")
        yes = box.addButton(f"同意，交給 {name}", QtWidgets.QMessageBox.AcceptRole)
        box.addButton("不要", QtWidgets.QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            self._show_result({"status": "cancelled", "message": f"沒有把圖片交給 {name}。",
                               "next": "提供既有的 <圖片>.parts.json（放在圖片旁），或再按一鍵生成並同意交給 Agent 分析。"})
            return
        wd, image, motions = self.workdir, self.image, self.selected_anims()

        def work(p, c):
            p("analyze", 0.0, f"{name} 正在分析角色圖片（可能需要幾分鐘）")
            made = agent.make_parts(image, wd, which=key)
            if not _ok(made) or c():
                return made if not _ok(made) else {**made, "status": "cancelled", "message": "已取消：parts.json 已寫出，尚未生成"}
            return service.generate(wd, motions, progress=p, cancelled=c, image=image)
        self._start("agent-generate", work, after=lambda r: self._reload())

    def apply_now(self):
        wd = self.workdir
        self._start("animate", lambda p, c: service.apply_params(wd, progress=p, cancelled=c), after=lambda r: self._reload())

    def send_prompt(self):
        text = self.editPrompt.text().strip()
        key, _info = _pick_agent(self.agent_info)
        if not text or key is None or self.workdir is None:
            return
        wd, motion = self.workdir, self.comboAnim.currentData()

        def work(p, c):
            p("agent", 0.0, f"{AGENT_NAMES[key]} 正在把需求換成參數")
            r = agent.adjust_motion(wd, text, which=key, motion=motion)
            if not _ok(r) or c():
                return r
            applied = service.apply_params(wd, progress=p, cancelled=c)
            return {**applied, "message": f"{r.get('message', '')}；{applied.get('message', '')}"} if _ok(applied) else applied
        if self._start("prompt", work, after=lambda r: self._reload()):
            self._log(f"需求：{text}")
            self.editPrompt.clear()

    def export(self):
        target = QtWidgets.QFileDialog.getExistingDirectory(self, "選擇匯出資料夾")
        if target:
            wd = self.workdir
            self._start("export", lambda p, c: service.export_assets(wd, target))

    def replace_part(self):
        item = self.listParts.currentItem()
        if item is None:
            self.statusBar().showMessage("請先在左側部件清單選一個部件", 10000)
            return
        part = item.text()
        png, _ = QtWidgets.QFileDialog.getOpenFileName(self, f"選擇取代「{part}」的 PNG", "", "PNG (*.png)")
        if png:
            wd = self.workdir
            self._start("part", lambda p, c: service.replace_part(wd, part, png, progress=p, cancelled=c),
                        after=lambda r: self._refresh_preview())

    def _after_check(self, result):
        for c in result.get("checks", []):
            self._log(f"  {c['name']}：{c['status']} {c.get('detail', '')}".rstrip())

    # ---------- 滑桿：放開後 400 ms 送出；工作進行中只保留最後一次 ----------
    def _on_slider_action(self, key, action):
        # 鍵盤、滾輪、點溝槽沒有「放開」，也走同一條 debounce；拖動交給 sliderReleased
        if action != QtWidgets.QAbstractSlider.SliderMove:
            QtCore.QTimer.singleShot(0, lambda: self._queue_param(key, self.sliders[key].value() / 100))

    def _queue_param(self, key, value):
        motion = self.comboAnim.currentData()
        if self.workdir is None or motion is None:
            return
        self.pending[(motion, key)] = value
        if value is None:
            s = self.sliders[key]
            s.blockSignals(True)
            s.setValue(round(service.PARAMS[key]["default"] * 100))
            s.blockSignals(False)
            self.value_labels[key].setText(f"{s.value()}%")
        self.debounce.start()

    def _flush_params(self):
        if not self.pending or self.job is not None:
            return  # 工作進行中：結束時 _on_done 會再送一次最後的值
        batch, self.pending = self.pending, {}
        wd = self.workdir
        for (motion, key), value in batch.items():
            r = service.set_param(wd, motion, key, value)
            if not _ok(r):
                self._show_result(r)
                return
            self.params = r.get("params", self.params)
            self._log(r.get("message", ""))
        self._start("animate", lambda p, c: service.apply_params(wd, progress=p, cancelled=c), after=self._after_apply)

    # ---------- 部件 ----------
    def _on_part_selected(self):
        if self.btnShowLayers.isChecked():
            self._refresh_preview()
        else:
            self.btnShowLayers.setChecked(True)  # 標示部件只在分層結果裡有意義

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
        self.btnLog.setText("執行紀錄 ▾" if on else "執行紀錄 ▸")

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
        self.btnOutput.setToolTip(f"新專案的輸出位置：{self.out_root or Path('output').resolve()}（按這裡改選）")

    def _pick_out_root(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "選擇新專案的輸出位置", self.out_root or "")
        if path:
            self.out_root = service.out_root(path)
            self._show_out_root()
            self.statusBar().showMessage(f"新專案會建在 {self.out_root}", 10000)

    def _open_output(self):
        target = Path(self.workdir) if self.workdir else Path("output").resolve()
        if target.is_dir():
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(target)))
        else:
            self.statusBar().showMessage(f"還沒有輸出資料夾：{target}", 10000)

    def open_env(self):
        dlg = EnvDialog(self, self.agent_info)
        dlg.exec()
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
                self, "工作進行中", "工作進行中，關閉後會在這個階段結束時停止（已完成的階段會保留）。確定要關閉嗎？",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            if ans != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
            self.hide()  # 一鍵生成、Agent 無法中途停止：先隱藏視窗再等它結束，不讓視窗停在「沒有回應」
        for job in (self.job, getattr(self, "_detector", None), getattr(self, "_env_job", None)):
            if job is not None:
                job.cancel()
                job.wait()
        super().closeEvent(event)


def _environment():
    """service.environment() 讀設定檔與外部工具；任何錯誤都轉成一列「環境檢查失敗」，不讓視窗開不起來。"""
    try:
        return list(service.environment())
    except Exception as exc:  # noqa: BLE001
        return [{"name": "環境檢查", "status": "FAIL", "detail": f"無法完成檢查：{exc}", "fix": "按「重新檢查」再試一次"}]


def _needs_setup(env):
    return any(i.get("name") in ESSENTIAL | {"環境檢查"} and i.get("status") != "PASS" for i in env)


def selftest(win, workdir, out):
    """驗收用：走 UI 的同一條路徑（按鈕、滑桿、工作佇列）開啟專案→開 Viewer→Happy 幅度 130%→還原→匯出，逐步寫 JSON。"""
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
        return {"result": "PASS" if st["running"] and parent == os.getpid() else "FAIL", "label": label, "viewer_pid": st["pid"],
                "viewer_parent_pid": parent, "app_pid": os.getpid()}

    def s_energy():
        win.comboAnim.setCurrentIndex(win.comboAnim.findData("happy"))
        s = win.sliders["energy"]

        def go():
            s.setSliderDown(True)
            s.setValue(130)
            s.setSliderDown(False)
        label = run(go)
        params = service.get_params(workdir)["happy"]
        st = service.viewer_status(workdir)
        ok = label == "成功" and params["energy"] == 1.3 and st["pid"] == rec.get("viewer_pid")
        return {"result": "PASS" if ok else "FAIL", "label": label, "energy": params["energy"], "viewer_pid": st["pid"],
                "error": None if ok else win.labelError.text()}

    def s_restore():
        label = run(win.btnRestore.click)
        st = service.viewer_status(workdir)
        params = service.get_params(workdir)["happy"]
        ok = label == "成功" and params["energy"] != 1.3 and st["pid"] == rec.get("viewer_pid")
        return {"result": "PASS" if ok else "FAIL", "label": label, "energy_after": params["energy"],
                "slider": win.sliders["energy"].value(), "viewer_pid": st["pid"]}

    def s_export():
        dest = out / "exported"
        orig = QtWidgets.QFileDialog.getExistingDirectory
        QtWidgets.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(dest))
        try:
            label = run(win.btnExport.click)
        finally:
            QtWidgets.QFileDialog.getExistingDirectory = orig
        root = dest / Path(workdir).name
        ver = json.loads((root / "character.json").read_text(encoding="utf-8"))["skeleton"].get("spine")
        same = (root / "character.json").read_bytes() == (Path(workdir) / "spine" / "character.json").read_bytes()
        files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        ok = label == "成功" and ver == "3.8.99" and same and "character.atlas" in files
        return {"result": "PASS" if ok else "FAIL", "label": label, "spine": ver, "json_matches_workdir": same,
                "files": len(files), "path": str(root)}

    for name, fn in (("開啟專案", s_open), ("開啟 Viewer", s_viewer), ("Happy 幅度 130%", s_energy),
                     ("版本還原", s_restore), ("匯出", s_export)):
        step(name, fn)
    win.grab().save(str(out / "selftest.png"))
    alive = service.viewer_status(workdir)["running"]
    rec["viewer_pid_unchanged"] = all(s.get("viewer_pid") in (None, rec.get("viewer_pid")) for s in rec["steps"])
    rec["viewer_close"] = service.viewer_close(workdir).get("status") if alive else "not_running"
    rec["result"] = "PASS" if all(s["result"] == "PASS" for s in rec["steps"]) and rec["viewer_pid_unchanged"] else "FAIL"
    rec["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    save()
    return 0 if rec["result"] == "PASS" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="character_to_spine_assistant")
    parser.add_argument("--open", dest="open_dir", help="啟動後開啟這個角色工作目錄")
    parser.add_argument("--screenshot", help="開啟後把整個視窗存成這張 PNG 並結束（驗收用）")
    parser.add_argument("--selftest", help="驗收用：對這個工作目錄跑 開啟→Viewer→調幅度→還原→匯出，結果寫到 --out 後結束")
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
        os.environ.setdefault("C2S_VIEWER_BACKGROUND", "1")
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
