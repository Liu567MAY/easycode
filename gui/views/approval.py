"""显示宿主的原始操作预览，默认拒绝，仅对本次操作生效。"""

from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QWidget

from gui.layouts.approval import setup_approval


class ApprovalDialog(QDialog):
    cancel_task = Signal()

    def __init__(self, preview: str, parent: QWidget) -> None:
        """用完整预览和所属窗口构建非阻塞审批框，无返回值。"""
        super().__init__(parent)
        setup_approval(self)
        safe = "".join(c if c.isprintable() or c in "\n\t" else ascii(c)[1:-1] for c in preview)
        self.preview.setPlainText(safe)
        self.deny.clicked.connect(self.reject)
        self.allow.clicked.connect(self.accept)
        self.deny.setFocus()
        QShortcut(QKeySequence("Ctrl+C"), self, activated=self.cancel_task.emit)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=parent.close)
        scroll = self.preview.verticalScrollBar()
        QShortcut(QKeySequence("PgUp"), self, activated=lambda: scroll.setValue(scroll.value() - scroll.pageStep()))
        QShortcut(QKeySequence("PgDown"), self, activated=lambda: scroll.setValue(scroll.value() + scroll.pageStep()))
