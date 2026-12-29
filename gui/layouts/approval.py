"""非阻塞审批窗口的布局。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

if TYPE_CHECKING:
    from gui.views.approval import ApprovalDialog


def setup_approval(dialog: ApprovalDialog) -> None:
    """在传入的审批框中创建预览和操作按钮，无返回值。"""
    dialog.setWindowTitle("EasyCode · 操作审批")
    dialog.resize(610, 330)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 22, 24, 22)
    layout.setSpacing(16)
    layout.addWidget(QLabel("确认本次操作", objectName="sectionTitle"))
    dialog.preview = QPlainTextEdit(objectName="preview")
    dialog.preview.setReadOnly(True)
    dialog.preview.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    layout.addWidget(dialog.preview, 1)
    actions = QHBoxLayout()
    actions.addWidget(QLabel("Ctrl+C 取消整轮任务", objectName="muted"))
    actions.addStretch()
    dialog.deny = QPushButton("拒绝 (Esc)", objectName="secondary")
    dialog.allow = QPushButton("允许一次", objectName="primary")
    actions.addWidget(dialog.deny)
    actions.addWidget(dialog.allow)
    layout.addLayout(actions)
