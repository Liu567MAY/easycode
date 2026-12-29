"""主窗口的三栏布局和输入区。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from gui.styles.theme import icon

if TYPE_CHECKING:
    from gui.views.window import MainWindow


def setup_workspace(window: MainWindow, workspace: Path, model_name: str) -> None:
    """把工作区及模型信息和窗口提供的视图组装为三栏，无返回值。"""
    window.setWindowTitle("EasyCode")
    window.resize(1280, 800)
    window.setMinimumSize(780, 500)
    columns = QHBoxLayout(window)
    columns.setContentsMargins(0, 0, 0, 0)
    columns.setSpacing(0)
    columns.addWidget(window.sessions)
    center = QVBoxLayout()
    center.setSpacing(0)
    center.addWidget(_header(window))
    window.pages = QStackedWidget()
    window.pages.addWidget(_welcome(window))
    window.pages.addWidget(window.chat)
    center.addWidget(window.pages, 1)
    center.addWidget(_composer(window, workspace, model_name))
    columns.addLayout(center, 1)
    columns.addWidget(window.details)


def _header(window: MainWindow) -> QWidget:
    """创建显示会话和运行详情开关的顶栏，返回所属窗口的顶栏组件。"""
    bar = QWidget(objectName="header")
    row = QHBoxLayout(bar)
    row.setContentsMargins(19, 10, 18, 10)
    window.title = QLabel(textFormat=Qt.TextFormat.PlainText, objectName="title")
    window.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    row.addWidget(window.title, 1)
    window.toggle = QCheckBox("运行详情", checked=True)
    window.toggle.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    row.addWidget(window.toggle)
    return bar


def _welcome(window: MainWindow) -> QWidget:
    """按所属窗口的图标创建并返回欢迎页。"""
    page = QWidget()
    column = QVBoxLayout(page)
    column.setSpacing(8)
    column.addStretch()
    logo = QLabel(objectName="welcomeLogo")
    logo.setPixmap(window.windowIcon().pixmap(QSize(86, 96), window.devicePixelRatioF()))
    column.addWidget(logo, 0, Qt.AlignmentFlag.AlignCenter)
    column.addWidget(QLabel("EasyCode", objectName="welcome"), 0, Qt.AlignmentFlag.AlignCenter)
    line = QLabel("解放双手，Coding 只需一杯奶茶的时间。", objectName="muted")
    column.addWidget(line, 0, Qt.AlignmentFlag.AlignCenter)
    column.addStretch()
    return page


def _composer(window: MainWindow, workspace: Path, model_name: str) -> QWidget:
    """按窗口、工作区路径和模型名称创建并返回输入区。"""
    area = QWidget()
    column = QVBoxLayout(area)
    column.setContentsMargins(16, 8, 16, 14)
    column.setSpacing(7)
    box = QFrame(objectName="composer")
    layout = QVBoxLayout(box)
    layout.setContentsMargins(13, 9, 12, 11)
    layout.setSpacing(8)
    window.editor.setPlaceholderText("输入任务，或使用 / 命令")
    window.editor.setFixedHeight(51)
    layout.addWidget(window.editor)
    actions = QHBoxLayout()
    actions.setSpacing(8)
    model = QLabel("DeepSeek Flash", objectName="chip")
    model.setToolTip(model_name)
    actions.addWidget(model)
    window.folder = QPushButton(icon("folder"), "", objectName="chip")
    label = window.folder.fontMetrics().elidedText(window.project, Qt.TextElideMode.ElideMiddle, 114)
    window.folder.setText(label.replace("&", "&&"))
    window.folder.setToolTip(f"搜索此工作区的会话\n{workspace}")
    actions.addWidget(window.folder)
    window.mode = QPushButton(icon("lock"), "只读", objectName="mode", checkable=True)
    actions.addWidget(window.mode)
    actions.addStretch()
    window.send = QPushButton(icon("arrow"), "", objectName="send")
    window.send.setToolTip("发送  Enter")
    window.send.setAccessibleName("发送")
    actions.addWidget(window.send)
    layout.addLayout(actions)
    column.addWidget(box)
    window.hint = QLabel(objectName="muted", textFormat=Qt.TextFormat.PlainText)
    window.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    column.addWidget(window.hint)
    return area
