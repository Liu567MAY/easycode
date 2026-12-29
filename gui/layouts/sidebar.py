"""会话侧栏的控件和排列。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout

from gui.styles.theme import PROJECT_COLOR, icon

if TYPE_CHECKING:
    from gui.views.sidebar import Sessions


def setup_sidebar(panel: Sessions, workspace: Path) -> None:
    """在侧栏中创建指定工作区的导航控件，无返回值。"""
    panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    panel.setFixedWidth(236)
    column = QVBoxLayout(panel)
    column.setContentsMargins(8, 2, 4, 10)
    column.setSpacing(2)
    panel.create = QPushButton(icon("new_chat"), "  新建会话", objectName="newSession")
    panel.create.setIconSize(QSize(18, 18))
    panel.create.setToolTip("新建会话  Ctrl+K")
    column.addWidget(panel.create)
    panel.search = QLineEdit(placeholderText="搜索", clearButtonEnabled=True, objectName="sessionSearch")
    panel.search.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
    panel.search.setTextMargins(6, 0, 0, 0)
    column.addWidget(panel.search)
    column.addSpacing(14)
    heading = QHBoxLayout()
    heading.setContentsMargins(8, 0, 6, 0)
    heading.addWidget(QLabel("项目", objectName="projects"))
    heading.addStretch()
    panel.refresh = QPushButton(icon("refresh"), "", objectName="smallButton")
    panel.refresh.setToolTip("刷新会话列表  /sessions")
    heading.addWidget(panel.refresh)
    column.addLayout(heading)

    panel.project = QPushButton(objectName="project", checkable=True, checked=True)
    panel.project.setToolTip(str(workspace))
    panel.project.setAccessibleName(workspace.name or str(workspace))
    row = QHBoxLayout(panel.project)
    row.setContentsMargins(3, 0, 8, 0)
    row.setSpacing(7)
    panel.chevron = QLabel()
    row.addWidget(panel.chevron)
    folder = QLabel()
    folder.setPixmap(icon("folder", PROJECT_COLOR).pixmap(17, 17))
    row.addWidget(folder)
    name = QLabel(textFormat=Qt.TextFormat.PlainText)
    name.setText(name.fontMetrics().elidedText(workspace.name or str(workspace), Qt.TextElideMode.ElideMiddle, 154))
    row.addWidget(name, 1)
    column.addWidget(panel.project)

    panel.empty = QLabel("暂无历史会话", objectName="emptySessions")
    column.addWidget(panel.empty)
    panel.items = QListWidget(objectName="sessions")
    panel.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.items.setUniformItemSizes(True)
    column.addWidget(panel.items, 1)
    column.addStretch()
    panel.commands = QPushButton(icon("keyboard"), "  命令与快捷键", objectName="commands")
    column.addWidget(panel.commands)
