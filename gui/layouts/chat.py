"""对话滚动区、代码块与工具行的控件排列。"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QTextOption
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QTextEdit, QVBoxLayout, QWidget

from gui.styles.theme import icon


def paragraph(text: str, style: str) -> QLabel:
    """用原文和样式名创建可选择的纯文本段落，返回标签。"""
    label = QLabel(text, textFormat=Qt.TextFormat.PlainText, objectName=style, wordWrap=True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def question_bubble(text: str) -> QWidget:
    """按提问原文返回靠右排列的气泡，短句按内容收紧，长句随中栏折行。"""
    bubble = QWidget(objectName="questionLine")
    row = QHBoxLayout(bubble)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    label = paragraph(text, "question")
    # Qt 启用折行后会猜测首选宽度，先按实际字体和内边距测量原文。
    label.setWordWrap(False)
    label.ensurePolished()
    label.setMaximumWidth(label.sizeHint().width())
    label.setWordWrap(True)
    row.addStretch(1)
    # 最窄中栏下气泡可用 300px。QLabel 无法在无空格的长标识符内折行。
    if label.minimumSizeHint().width() > 300:
        bubble.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(_wrapped_question(text, label.maximumWidth()), 5)
    else:
        row.addWidget(label, 5)
    return bubble


def _wrapped_question(text: str, width: int) -> QTextEdit:
    """根据原文和自然宽度创建能在单词内折行的只读气泡，返回文本控件。"""
    line = QTextEdit(objectName="question", readOnly=True)
    line.setMaximumWidth(width)
    line.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    line.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    line.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    line.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    line.document().setDocumentMargin(0)
    line.setPlainText(text)
    line.ensurePolished()
    margins = line.contentsMargins()
    padding = margins.top() + margins.bottom()
    line.document().documentLayout().documentSizeChanged.connect(
        lambda size: line.setFixedHeight(round(size.height()) + padding + 1)
    )
    return line


def setup_code_block(block: QScrollArea, numbers: str, source: str) -> None:
    """在代码滚动区并排显示行号和已转义的富文本，无返回值。"""
    body = QWidget()
    layout = QHBoxLayout(body)
    layout.setContentsMargins(15, 13, 15, 13)
    layout.setSpacing(18)
    layout.addWidget(QLabel(numbers, objectName="numbers", alignment=Qt.AlignmentFlag.AlignRight))
    label = QLabel(source, objectName="source")
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(label)
    block.setWidget(body)
    block.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)


def setup_transcript(area: QScrollArea) -> QVBoxLayout:
    """为传入的聊天滚动区建立内容页，返回消息纵向布局。"""
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    # 滚动区占满中栏，正文与输入框在宽窗口中保持相同的阅读宽度。
    row = QHBoxLayout(body)
    row.setContentsMargins(0, 0, 0, 0)
    messages = QWidget(objectName="messages")
    row.addWidget(messages)
    column = QVBoxLayout(messages)
    column.setAlignment(Qt.AlignmentFlag.AlignTop)
    column.setContentsMargins(16, 12, 16, 18)
    column.setSpacing(22)
    area.setWidget(body)
    return column


def tool_group() -> tuple[QPushButton, QWidget]:
    """无参数，返回一批工具的折叠按钮和回执容器。"""
    group = QWidget()
    rows = QVBoxLayout(group)
    rows.setContentsMargins(0, 0, 0, 0)
    rows.setSpacing(4)
    toggle = QPushButton(icon("down"), " 工具调用", objectName="toolHeader", checkable=True, checked=True)
    return toggle, group


def tool_row(text: str, symbol: QIcon) -> QWidget:
    """按回执文字和图标创建工具行并返回。"""
    row = QWidget(objectName="toolRow")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(9, 5, 9, 5)
    mark = QLabel()
    mark.setPixmap(symbol.pixmap(14, 14))
    layout.addWidget(mark)
    layout.addWidget(paragraph(text, "toolText"), 1)
    return row
