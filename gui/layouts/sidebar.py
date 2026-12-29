"""会话侧栏的控件和排列。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget

from gui.styles.theme import icon

if TYPE_CHECKING:
    from gui.views.sidebar import Sessions


def setup_sidebar(panel: Sessions, workspace: Path) -> None:
    """在侧栏中创建指定工作区的导航控件，无返回值。"""
    panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    panel.setMinimumWidth(188)
    column = QVBoxLayout(panel)
    column.setContentsMargins(7, 9, 7, 6)
    column.setSpacing(1)
    panel.search = QLineEdit(placeholderText="搜索会话", clearButtonEnabled=True, objectName="sessionSearch")
    panel.search.addAction(icon("search", "#757578"), QLineEdit.ActionPosition.LeadingPosition)
    panel.search.setTextMargins(3, 0, 0, 0)
    column.addWidget(panel.search)
    column.addSpacing(9)

    panel.create = QPushButton(icon("new_chat"), "  新建会话", objectName="newSession")
    panel.create.setToolTip("新建会话  Ctrl+K")
    panel.create.setIconSize(QSize(14, 14))
    _shortcut(panel.create, "Ctrl+K")
    column.addWidget(panel.create)
    panel.refresh = QPushButton(icon("clock"), "  最近会话", objectName="recent")
    panel.refresh.setIconSize(QSize(14, 14))
    panel.refresh.setToolTip("刷新会话列表并显示最近更新的会话")
    column.addWidget(panel.refresh)
    column.addSpacing(18)
    column.addWidget(QLabel("项目", objectName="projects"))
    column.addSpacing(4)

    panel.project = QPushButton(objectName="project", checkable=True, checked=True)
    panel.project.setToolTip(str(workspace))
    panel.project.setAccessibleName(workspace.name or str(workspace))
    row = QHBoxLayout(panel.project)
    row.setContentsMargins(2, 0, 6, 0)
    row.setSpacing(4)
    panel.chevron = QLabel()
    row.addWidget(panel.chevron)
    folder = QLabel()
    folder.setPixmap(icon("folder").pixmap(14, 14))
    row.addWidget(folder)
    panel.name = QLabel(textFormat=Qt.TextFormat.PlainText, objectName="projectName")
    panel.name.setMinimumWidth(0)
    row.addWidget(panel.name, 1)
    column.addWidget(panel.project)

    panel.empty = QLabel("暂无历史会话", objectName="emptySessions")
    column.addWidget(panel.empty)
    panel.items = QListWidget(objectName="sessions")
    panel.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.items.setUniformItemSizes(True)
    column.addWidget(panel.items, 1)
    column.addStretch()
    column.addWidget(QWidget(objectName="divider"))
    panel.commands = QPushButton(icon("keyboard"), "  命令与快捷键", objectName="commands")
    panel.commands.setIconSize(QSize(14, 14))
    _shortcut(panel.commands, "Ctrl+/")
    column.addWidget(panel.commands)


def _shortcut(button: QPushButton, keys: str) -> None:
    """把已有的快捷键提示放在按钮末端，点击文字仍触发原按钮，无返回值。"""
    line = QHBoxLayout(button)
    line.setContentsMargins(0, 0, 8, 0)
    hint = QLabel(keys, objectName="keyHint")
    hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    line.addStretch()
    line.addWidget(hint)
