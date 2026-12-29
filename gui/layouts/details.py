"""运行详情栏与时间线行的布局。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from gui.styles.theme import icon

if TYPE_CHECKING:
    from gui.views.details import RunDetails


def setup_details(panel: RunDetails) -> None:
    """在传入的详情栏中创建状态、用量和工具控件，无返回值。"""
    panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    frame = QVBoxLayout(panel)
    frame.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea(widgetResizable=True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    scroll.setWidget(body)
    frame.addWidget(scroll)
    column = QVBoxLayout(body)
    column.setContentsMargins(18, 15, 18, 18)
    column.setSpacing(12)
    panel.collapse = QPushButton(icon("minus"), "", objectName="smallButton")
    panel.collapse.setToolTip("收起运行详情")
    column.addLayout(_detail_row("运行详情", panel.collapse, "sectionTitle"))
    column.addWidget(QWidget(objectName="divider"))
    panel.status = QLabel("就绪", objectName="status")
    column.addWidget(panel.status)
    column.addSpacing(6)
    panel.usage = QLabel(objectName="value")
    panel.usage.setToolTip("会话消息经摘要与工具输出精简后的估算，不含系统提示词和工具定义。")
    column.addLayout(_detail_row("上下文", panel.usage))
    panel.gauge = QProgressBar(textVisible=False)
    panel.gauge.setFixedHeight(7)
    column.addWidget(panel.gauge)
    panel.timeline.hide()
    panel.timeline.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    column.addWidget(panel.timeline)
    column.addWidget(QWidget(objectName="divider"))
    panel.compression = QLabel(objectName="value")
    column.addLayout(_detail_row("压缩状态", panel.compression, "caption"))
    column.addWidget(QWidget(objectName="divider"))
    column.addSpacing(4)
    panel.count = QLabel("0", objectName="count")
    column.addLayout(_detail_row("工具调用", panel.count))
    panel.empty = QLabel("本轮暂无工具调用", objectName="muted")
    column.addWidget(panel.empty)
    panel.receipts = QListWidget(objectName="receipts")
    panel.receipts.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.receipts.setWordWrap(True)
    panel.receipts.setSpacing(3)
    panel.receipts.setMinimumHeight(95)
    column.addWidget(panel.receipts, 1)
    panel.run_id = QLabel(objectName="runId", wordWrap=True, textFormat=Qt.TextFormat.PlainText)
    panel.run_id.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    column.addWidget(panel.run_id)


def _detail_row(title: str, value: QWidget, style: str = "label") -> QHBoxLayout:
    """按标题、右侧控件和标题样式返回两端对齐的详情行。"""
    row = QHBoxLayout()
    row.addWidget(QLabel(title, objectName=style))
    row.addStretch()
    row.addWidget(value)
    return row


def timeline_row(action: str, time: str) -> QWidget:
    """按事件和时间文字返回一行时间线控件。"""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(1, 0, 1, 0)
    layout.addWidget(QLabel("○", objectName="dot"))
    layout.addWidget(QLabel(action, textFormat=Qt.TextFormat.PlainText), 1)
    layout.addWidget(QLabel(time, objectName="muted"))
    return row
