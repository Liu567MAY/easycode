"""运行详情栏与时间线行的布局。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QProgressBar, QPushButton, QVBoxLayout, QWidget

from gui.styles.theme import icon

if TYPE_CHECKING:
    from gui.views.details import RunDetails


def setup_details(panel: RunDetails) -> None:
    """在传入的详情栏中创建状态、用量和工具控件，无返回值。"""
    panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    panel.setFixedWidth(318)
    column = QVBoxLayout(panel)
    column.setContentsMargins(18, 15, 18, 18)
    column.setSpacing(12)
    heading = QHBoxLayout()
    heading.addWidget(QLabel("运行详情", objectName="sectionTitle"))
    heading.addStretch()
    panel.collapse = QPushButton(icon("minus"), "", objectName="smallButton")
    panel.collapse.setToolTip("收起运行详情")
    heading.addWidget(panel.collapse)
    column.addLayout(heading)
    column.addWidget(QWidget(objectName="divider"))
    panel.status = QLabel("就绪", objectName="status")
    column.addWidget(panel.status)
    column.addSpacing(6)
    context = QHBoxLayout()
    context.addWidget(QLabel("上下文", objectName="label"))
    context.addStretch()
    panel.usage = QLabel(objectName="value")
    panel.usage.setToolTip("会话消息经摘要与工具输出精简后的估算，不含系统提示词和工具定义。")
    context.addWidget(panel.usage)
    column.addLayout(context)
    panel.gauge = QProgressBar(textVisible=False)
    panel.gauge.setFixedHeight(7)
    column.addWidget(panel.gauge)
    panel.timeline = QListWidget(objectName="timeline")
    panel.timeline.hide()
    panel.timeline.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    column.addWidget(panel.timeline)
    column.addWidget(QWidget(objectName="divider"))
    summary = QHBoxLayout()
    summary.addWidget(QLabel("压缩状态", objectName="caption"))
    summary.addStretch()
    panel.compression = QLabel(objectName="value")
    summary.addWidget(panel.compression)
    column.addLayout(summary)
    column.addWidget(QWidget(objectName="divider"))
    column.addSpacing(4)
    tools = QHBoxLayout()
    tools.addWidget(QLabel("工具调用", objectName="label"))
    tools.addStretch()
    panel.count = QLabel("0", objectName="count")
    tools.addWidget(panel.count)
    column.addLayout(tools)
    panel.empty = QLabel("本轮暂无工具调用", objectName="muted")
    column.addWidget(panel.empty)
    panel.receipts = QListWidget(objectName="receipts")
    panel.receipts.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.receipts.setWordWrap(True)
    panel.receipts.setSpacing(3)
    column.addWidget(panel.receipts, 1)
    panel.run_id = QLabel(objectName="runId", wordWrap=True, textFormat=Qt.TextFormat.PlainText)
    panel.run_id.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    column.addWidget(panel.run_id)


def timeline_row(action: str, time: str) -> QWidget:
    """按事件和时间文字返回一行时间线控件。"""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(1, 0, 1, 0)
    layout.addWidget(QLabel("○", objectName="dot"))
    layout.addWidget(QLabel(action, textFormat=Qt.TextFormat.PlainText), 1)
    layout.addWidget(QLabel(time, objectName="muted"))
    return row
