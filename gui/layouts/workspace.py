"""主窗口的三栏布局、工具栏和输入区。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from gui.styles.theme import icon

if TYPE_CHECKING:
    from gui.views.window import MainWindow


def setup_workspace(window: MainWindow, workspace: Path, model_name: str) -> None:
    """把工作区、模型和已有视图组装为可伸缩的三栏窗口，无返回值。"""
    window.setWindowTitle("EasyCode")
    window.resize(1280, 800)
    window.setMinimumSize(760, 490)
    layout = QHBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    window.splitter = QSplitter(Qt.Orientation.Horizontal, objectName="columns")
    layout.addWidget(window.splitter)
    window.splitter.addWidget(window.sessions)
    pane = QFrame(objectName="chatPane")
    pane.setMinimumWidth(400)
    center = QVBoxLayout(pane)
    center.setContentsMargins(0, 0, 0, 0)
    center.setSpacing(0)
    center.addWidget(_header(window))
    window.pages = QStackedWidget()
    window.pages.addWidget(_welcome(window))
    window.pages.addWidget(window.chat)
    center.addWidget(window.pages, 1)
    footer = QHBoxLayout()
    footer.addWidget(_composer(window, workspace, model_name))
    center.addLayout(footer)
    window.splitter.addWidget(pane)
    window.right = QStackedWidget(objectName="rightPane")
    window.right.setMinimumWidth(284)
    window.right.addWidget(window.prompts)
    window.right.addWidget(window.details)
    window.splitter.addWidget(window.right)
    # 窗口缩放时由聊天区吸收余量，侧栏保留用户拖出的宽度。
    window.splitter.setHandleWidth(1)
    window.splitter.setCollapsible(1, False)
    window.splitter.setStretchFactor(1, 1)
    left, right = 207, 296
    window.splitter.setSizes([left, window.width() - left - right, right])


def _header(window: MainWindow) -> QWidget:
    """为传入的窗口创建并返回聊天区顶栏，应用名称由系统标题栏显示。"""
    bar = QWidget(objectName="header")
    row = QHBoxLayout(bar)
    row.setContentsMargins(16, 0, 11, 0)
    row.setSpacing(8)
    window.title = QLabel(textFormat=Qt.TextFormat.PlainText, objectName="title")
    window.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    row.addWidget(window.title, 1)
    window.toggle = QPushButton(icon("activity"), " 运行详情", objectName="runToggle", checkable=True)
    window.toggle.setIconSize(QSize(14, 14))
    window.toggle.setToolTip("查看工具调用、上下文用量和压缩状态")
    window.prompt_button = QPushButton(icon("panel"), "", objectName="panelToggle", checkable=True, checked=True)
    window.prompt_button.setAccessibleName("快捷提示词")
    window.prompt_button.setIconSize(QSize(15, 15))
    window.prompt_button.setFixedSize(25, 24)
    window.prompt_button.setToolTip("显示或收起快捷提示词")
    row.addWidget(window.toggle)
    row.addWidget(window.prompt_button)
    return bar


def _welcome(window: MainWindow) -> QWidget:
    """用所属窗口原有的像素图标构建并返回欢迎页。"""
    page = QWidget(objectName="welcomePage")
    column = QVBoxLayout(page)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(6)
    column.addStretch(2)
    logo = QLabel(objectName="welcomeLogo")
    logo.setPixmap(window.windowIcon().pixmap(QSize(60, 78), window.devicePixelRatioF()))
    column.addWidget(logo, 0, Qt.AlignmentFlag.AlignCenter)
    column.addWidget(QLabel("EasyCode", objectName="welcome"), 0, Qt.AlignmentFlag.AlignCenter)
    column.addSpacing(3)
    line = QLabel("解放双手，coding只需要一杯奶茶的时间", objectName="greeting")
    column.addWidget(line, 0, Qt.AlignmentFlag.AlignCenter)
    detail = QLabel("让我帮你更高效地探索项目、解决问题、编写优质代码。", objectName="welcomeDetail")
    column.addWidget(detail, 0, Qt.AlignmentFlag.AlignCenter)
    column.addStretch(3)
    return page


def _composer(window: MainWindow, workspace: Path, model_name: str) -> QWidget:
    """为传入的窗口、工作区和模型创建带内联操作的输入区并返回。"""
    area = QWidget(objectName="composeArea")
    column = QVBoxLayout(area)
    column.setContentsMargins(16, 6, 16, 11)
    column.setSpacing(6)
    window.hint = QLabel(objectName="hint", textFormat=Qt.TextFormat.PlainText)
    window.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    column.addWidget(window.hint)
    box = QFrame(objectName="composer")
    shadow = QGraphicsDropShadowEffect(box)
    shadow.setBlurRadius(19)
    shadow.setOffset(0, 2)
    shadow.setColor(QColor(0, 0, 0, 16))
    box.setGraphicsEffect(shadow)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(8, 6, 6, 6)
    layout.setSpacing(5)
    window.editor.setPlaceholderText("输入任务，或使用 / 命令...")
    layout.addWidget(window.editor)
    actions = QHBoxLayout()
    actions.setSpacing(5)
    window.folder = QPushButton(icon("folder"), "", objectName="folder")
    window.folder.setMinimumWidth(40)
    window.folder.setIconSize(QSize(14, 14))
    window.folder.setToolTip(f"搜索此工作区的会话\n{workspace}")
    window.folder.setAccessibleName("搜索工作区会话")
    actions.addWidget(window.folder)
    window.mode = QPushButton(objectName="mode", checkable=True)
    window.mode.setIconSize(QSize(14, 14))
    actions.addWidget(window.mode)
    actions.addStretch()
    spark = QLabel()
    spark.setPixmap(icon("spark").pixmap(14, 14))
    actions.addWidget(spark)
    model = QLabel("DeepSeek Flash", objectName="model")
    model.setToolTip(model_name)
    actions.addWidget(model)
    chevron = QLabel()
    chevron.setPixmap(icon("down").pixmap(11, 11))
    chevron.setToolTip(model_name)
    actions.addWidget(chevron)
    actions.addSpacing(4)
    window.send = QPushButton(objectName="send")
    window.send.setIconSize(QSize(15, 15))
    window.send.setFixedSize(24, 24)
    actions.addWidget(window.send)
    layout.addLayout(actions)
    column.addWidget(box)
    return area
