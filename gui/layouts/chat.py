"""对话滚动区、代码块与工具行的控件排列。"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from gui.styles.theme import icon


def paragraph(text: str, style: str) -> QLabel:
    """用原文和样式名创建可选择的纯文本段落，返回标签。"""
    label = QLabel(text, textFormat=Qt.TextFormat.PlainText, objectName=style, wordWrap=True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def setup_code_block(block: QScrollArea, numbers: str, source: str) -> None:
    """在代码滚动区并排显示行号和已转义的富文本，无返回值。"""
    body = QWidget()
    layout = QHBoxLayout(body)
    layout.setContentsMargins(15, 12, 15, 12)
    layout.setSpacing(18)
    layout.addWidget(QLabel(numbers, objectName="numbers", alignment=Qt.AlignmentFlag.AlignRight))
    label = QLabel(source, objectName="source")
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(label)
    block.setWidget(body)
    block.setFixedHeight(min(350, body.sizeHint().height() + 5))
    block.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)


def setup_transcript(area: QScrollArea) -> QVBoxLayout:
    """为传入的聊天滚动区建立内容页，返回消息纵向布局。"""
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    column = QVBoxLayout(body)
    column.setAlignment(Qt.AlignmentFlag.AlignTop)
    column.setContentsMargins(26, 24, 26, 20)
    column.setSpacing(16)
    area.setWidget(body)
    return column


def tool_group() -> tuple[QPushButton, QWidget]:
    """无参数，返回一批工具的折叠按钮和回执容器。"""
    group = QWidget()
    rows = QVBoxLayout(group)
    rows.setContentsMargins(0, 0, 0, 0)
    rows.setSpacing(7)
    toggle = QPushButton(icon("down"), " 工具调用", objectName="toolHeader", checkable=True, checked=True)
    return toggle, group


def tool_row(text: str, symbol: QIcon) -> QWidget:
    """按回执文字和图标创建工具行并返回。"""
    row = QWidget(objectName="toolRow")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(12, 7, 12, 7)
    mark = QLabel()
    mark.setPixmap(symbol.pixmap(17, 17))
    layout.addWidget(mark)
    layout.addWidget(paragraph(text, "toolText"), 1)
    return row
