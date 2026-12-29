"""快捷提示词的封面、列表、操作行和编辑对话框。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from gui.styles.theme import icon, toolbox_cover

if TYPE_CHECKING:
    from gui.views.prompts import PromptDialog, PromptPanel, PromptRow


def setup_prompts(panel: PromptPanel) -> None:
    """在传入的滚动区内排列封面、提示词列表和管理按钮，无返回值。"""
    panel.setWidgetResizable(True)
    panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget(objectName="playlist")
    column = QVBoxLayout(body)
    column.setContentsMargins(0, 0, 0, 18)
    column.setSpacing(0)
    column.addWidget(_album_header(panel))

    section = QHBoxLayout()
    section.setContentsMargins(16, 6, 16, 8)
    section.addWidget(QLabel("我的快捷操作", objectName="playlistSection"))
    panel.count = QLabel(objectName="playlistCount")
    section.addStretch()
    section.addWidget(panel.count)
    column.addLayout(section)

    panel.rows = QVBoxLayout()
    panel.rows.setContentsMargins(9, 0, 9, 0)
    panel.rows.setSpacing(0)
    column.addLayout(panel.rows)
    panel.message = QLabel(objectName="promptMessage", wordWrap=True)
    column.addWidget(panel.message)
    column.addStretch(1)
    panel.setWidget(body)


def _album_header(panel: PromptPanel) -> QFrame:
    """为传入的面板创建包含封面、说明和两项管理操作的页头并返回。"""
    header = QFrame(objectName="albumHeader")
    column = QVBoxLayout(header)
    column.setContentsMargins(16, 20, 16, 18)
    column.setSpacing(16)
    album = QHBoxLayout()
    album.setContentsMargins(0, 0, 0, 0)
    album.setSpacing(9)
    panel.cover = QLabel(objectName="toolboxCover", alignment=Qt.AlignmentFlag.AlignCenter)
    panel.cover.setPixmap(toolbox_cover(44, panel.devicePixelRatioF()))
    panel.cover.setFixedSize(46, 46)
    album.addWidget(panel.cover)
    info = QVBoxLayout()
    info.setSpacing(2)
    info.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    info.addWidget(QLabel("快捷提示词", objectName="playlistTitle"))
    info.addWidget(QLabel("给 Coding 配点灵感", objectName="subtitle"))
    album.addLayout(info, 1)
    column.addLayout(album)

    actions = QHBoxLayout()
    actions.setSpacing(8)
    panel.add = QPushButton(icon("plus", "white"), " 新增提示词", objectName="addPrompt")
    panel.manage = QPushButton(objectName="managePrompts", checkable=True)
    for button in (panel.add, panel.manage):
        button.setIconSize(QSize(15, 15))
        actions.addWidget(button, 1)
    column.addLayout(actions)
    return header


def setup_prompt_row(row: PromptRow, number: int) -> None:
    """给传入的提示词按钮排列序号、两行文字和独立操作按钮，无返回值。"""
    column = QVBoxLayout(row)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    layout = QHBoxLayout()
    layout.setContentsMargins(3, 4, 4, 6)
    layout.setSpacing(7)
    index = QLabel(str(number), objectName="promptIndex", alignment=Qt.AlignmentFlag.AlignCenter)
    index.setFixedWidth(20)
    layout.addWidget(index)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    row.title = QLabel(objectName="promptTitle", textFormat=Qt.TextFormat.PlainText)
    row.description = QLabel(objectName="promptDescription", textFormat=Qt.TextFormat.PlainText)
    for label in (row.title, row.description):
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text.addWidget(label)
    for label in (index, row.title, row.description):
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    layout.addLayout(text, 1)
    row.more = QPushButton(objectName="promptMore")
    row.more.setIconSize(QSize(18, 18))
    layout.addWidget(row.more)
    column.addLayout(layout, 1)
    column.addWidget(QFrame(objectName="trackDivider"))


def setup_prompt_dialog(dialog: PromptDialog) -> None:
    """为传入的编辑框创建标题、简介、填入内容和保存操作，无返回值。"""
    dialog.resize(478, 414)
    column = QVBoxLayout(dialog)
    column.setContentsMargins(24, 22, 24, 20)
    column.setSpacing(9)
    dialog.title = QLineEdit(objectName="promptField", placeholderText="例如：检查代码", maxLength=40)
    dialog.description = QLineEdit(objectName="promptField", placeholderText="简要说明这条提示词的用途", maxLength=100)
    dialog.content = QPlainTextEdit(objectName="promptField", placeholderText="点击列表项时填入输入框的文字")
    dialog.content.setTabChangesFocus(True)
    for caption, field in (("标题", dialog.title), ("简短描述", dialog.description), ("提示词内容", dialog.content)):
        column.addWidget(QLabel(caption, objectName="label"))
        column.addWidget(field)
    dialog.message = QLabel(objectName="promptMessage", wordWrap=True)
    column.addWidget(dialog.message)
    actions = QHBoxLayout()
    actions.addStretch()
    cancel = QPushButton("取消", objectName="secondary")
    cancel.clicked.connect(dialog.reject)
    dialog.save = QPushButton("保存", objectName="primary", default=True)
    actions.addWidget(cancel)
    actions.addWidget(dialog.save)
    column.addLayout(actions)
