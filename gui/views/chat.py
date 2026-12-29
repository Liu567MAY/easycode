"""输入快捷键和对话渲染。动态文本只作为文字显示。"""

import re

from PySide6.QtCore import QEvent, QPoint, QTimer, Qt, Signal
from PySide6.QtGui import QKeyEvent, QResizeEvent, QTextOption
from PySide6.QtWidgets import QPlainTextEdit, QScrollArea, QWidget

from gui.layouts.chat import paragraph, question_bubble, setup_code_block, setup_transcript, tool_group, tool_row
from gui.styles.theme import highlighted_code, icon, tool_icon


class PromptEditor(QPlainTextEdit):
    submitted = Signal()
    toggle_mode = Signal()
    page = Signal(int)

    def __init__(self) -> None:
        """无参数，启用按视口折行的草稿编辑器，保留原文中的换行，无返回值。"""
        super().__init__()
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 合并同一次输入或拖动产生的重排，等 Qt 完成折行后再测量。
        self._resize_timer = QTimer(self, singleShot=True)
        self._resize_timer.timeout.connect(self._fit_height)
        self.textChanged.connect(self._resize_timer.start)
        self._fit_height()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """接收视口尺寸变化，侧栏开合造成宽度改变时重新计算折行，无返回值。"""
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._resize_timer.start()

    def _fit_height(self) -> None:
        """无参数，按实际行高扩展至六行，超出后在输入区纵向滚动，无返回值。"""
        document = self.document()
        layout = document.documentLayout()
        block = document.begin()
        remaining = 6
        # 中英文和代码的行高可能不同，只测量前六个可见行。
        height = 2 * document.documentMargin()
        while block.isValid() and remaining:
            layout.ensureBlockLayout(block)
            lines = block.layout()
            count = min(remaining, lines.lineCount())
            if count:
                last = lines.lineAt(count - 1)
                height += last.y() + last.height()
                remaining -= count
            block = block.next()
        # 刚好等于排版高度时 Qt 仍会滚动一行，给光标留出两像素余量。
        target = max(36, round(height) + 2)
        if self.height() != target:
            self.setFixedHeight(target)
        self.ensureCursorVisible()

    def event(self, event: QEvent) -> bool:
        """接收 Qt 事件，在输入框内截获切换键和翻页键，返回是否已处理。"""
        if event.type() == QEvent.Type.KeyPress and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            key = event.key()
            if key == Qt.Key.Key_Tab:
                self.toggle_mode.emit()
                return True
            if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                self.page.emit(-1 if key == Qt.Key.Key_PageUp else 1)
                return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """接收按键，回车提交，组合键交给原生编辑器处理，无返回值。"""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            if not event.isAutoRepeat():
                self.submitted.emit()
            return
        super().keyPressEvent(event)


class CodeBlock(QScrollArea):
    def __init__(self, code: str) -> None:
        """用围栏内的代码建立独立滚动区，行号不进入复制内容，无返回值。"""
        super().__init__(objectName="codeBlock")
        numbers = "\n".join(str(i) for i in range(1, code.count("\n") + 2))
        setup_code_block(self, numbers, highlighted_code(code))

    def resizeEvent(self, event: QResizeEvent) -> None:
        """根据尺寸事件为长代码预留水平滚动条，不改变对话宽度，无返回值。"""
        super().resizeEvent(event)
        size = self.widget().sizeHint()
        extra = self.horizontalScrollBar().sizeHint().height() if size.width() > self.viewport().width() else 0
        self.setFixedHeight(min(350, size.height() + extra + 5))


class Transcript(QScrollArea):
    def __init__(self) -> None:
        """创建问答滚动区，无参数，无返回值。"""
        super().__init__()
        self.column = setup_transcript(self)
        self.group: QWidget | None = None
        self.target: QWidget | None = None
        self.verticalScrollBar().rangeChanged.connect(self.reveal)
        self.verticalScrollBar().actionTriggered.connect(self.stop_following)

    def reveal(self) -> None:
        """等滚动范围更新再定位到新增内容，长回答从开头显示，无参数，无返回值。"""
        if self.target is not None:
            scroll = self.verticalScrollBar()
            if self.target is self.widget():
                scroll.setValue(scroll.maximum())
            else:
                top = self.target.mapTo(self.widget(), QPoint()).y()
                scroll.setValue(max(0, top - 16))

    def stop_following(self) -> None:
        """用户主动滚动后保留阅读位置，不再跟随下一次布局变化，无参数，无返回值。"""
        self.target = None

    def clear(self) -> None:
        """移除所有可见轮次，不接触已保存的消息，无参数，无返回值。"""
        self.group = None
        self.target = None
        while self.column.count():
            self.column.takeAt(0).widget().deleteLater()

    def scroll_end(self) -> None:
        """在布局更新后滚到最新消息，无参数，无返回值。"""
        self.target = self.widget()
        scroll = self.verticalScrollBar()
        scroll.setValue(scroll.maximum())

    def question(self, prompt: str, *, live: bool = True) -> None:
        """按提问原文新增一轮，实时提交时滚到本轮起点，无返回值。"""
        self.group = None
        bubble = question_bubble(prompt)
        self.target = bubble if live else None
        self.column.addWidget(bubble)

    def add_tool(self, name: str, detail: str, success: bool) -> None:
        """按工具名、简短说明和状态添加可收起的回执，无返回值。"""
        if self.group is None:
            toggle, self.group = tool_group()
            toggle.toggled.connect(self.group.setVisible)
            toggle.toggled.connect(lambda opened: toggle.setIcon(icon("down" if opened else "right")))
            self.column.addWidget(toggle)
            self.column.addWidget(self.group)
        row = tool_row(f"{name}   {detail}", tool_icon(success, chat=True))
        self.target = row
        self.group.layout().addWidget(row)

    def answer(self, text: str, *, live: bool = True) -> None:
        """按回答中的代码围栏显示原文，仅新回答需要定位，返回值为空。"""
        for index, block in enumerate(re.split(r"(?m)^[ \t]*```[^\n]*(?:\n|$)", text)):
            body = block.strip("\r\n").replace("\r\n", "\n")
            if body:
                part = CodeBlock(body) if index % 2 else paragraph(body, "answer")
                if live:
                    self.target = part
                    live = False
                self.column.addWidget(part)

    def session_list(self, lines: list[str]) -> None:
        """接收本地会话编号与标题，显示可复制的纯文本列表，无返回值。"""
        self.target = paragraph("\n".join(lines) or "当前工作区还没有会话。", "sessions")
        self.column.addWidget(self.target)

    def notice(self, text: str) -> None:
        """展示状态或错误原文并定位到提示，无返回值。"""
        self.target = paragraph(text, "notice")
        self.column.addWidget(self.target)

    def page(self, direction: int) -> None:
        """按方向翻页，不改变草稿焦点，无返回值。"""
        scroll = self.verticalScrollBar()
        self.stop_following()
        scroll.setValue(scroll.value() + direction * scroll.pageStep())
