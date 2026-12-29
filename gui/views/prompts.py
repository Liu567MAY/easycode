"""快捷提示词只负责本地编辑和选择，提交模型仍须由用户确认发送。"""

from functools import partial
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox, QPushButton, QScrollArea, QWidget

from gui.layouts.prompts import setup_prompt_dialog, setup_prompt_row, setup_prompts
from gui.prompts import QuickPrompt
from gui.styles.theme import icon


class PromptRow(QPushButton):
    def __init__(self, number: int, prompt: QuickPrompt, editing: bool) -> None:
        """按序号、提示词和编辑状态创建可点击的列表行，无返回值。"""
        super().__init__(objectName="promptRow")
        self.prompt = prompt
        setup_prompt_row(self, number)
        self.setAccessibleName(prompt.title)
        self.setToolTip(f"<b>{escape(prompt.title)}</b><br>{escape(prompt.description)}")
        action = "删除" if editing else "更多操作"
        self.more.setIcon(icon("trash", "#de2340") if editing else icon("more", "#454856"))
        self.more.setToolTip(action)
        self.more.setAccessibleName(f"{action} {prompt.title}")

    def resizeEvent(self, event: QResizeEvent) -> None:
        """在尺寸变化后省略放不下的文字，原始提示词保持完整，无返回值。"""
        super().resizeEvent(event)
        for label, text in ((self.title, self.prompt.title), (self.description, self.prompt.description)):
            label.setText(label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, label.width()))


class PromptDialog(QDialog):
    saved = Signal(object)

    def __init__(self, parent: QWidget, prompt: QuickPrompt | None) -> None:
        """用所属窗口和可选的原提示词初始化表单，无返回值。"""
        super().__init__(parent)
        setup_prompt_dialog(self)
        self.setWindowTitle("编辑提示词" if prompt else "新增提示词")
        if prompt:
            self.title.setText(prompt.title)
            self.description.setText(prompt.description)
            self.content.setPlainText(prompt.content)
        self.title.setFocus()
        self.save.clicked.connect(self.submit)

    def submit(self) -> None:
        """无参数，校验输入并发出待保存内容，落盘成功前保留表单，无返回值。"""
        title = self.title.text().strip()
        description = self.description.text().strip()
        content = self.content.toPlainText().strip()
        if not (title and description and content):
            self.message.setText("请填写标题、简短描述和提示词内容。")
            return
        self.saved.emit(QuickPrompt(title=title, description=description, content=content))


class PromptPanel(QScrollArea):
    selected = Signal(str)
    save_requested = Signal(list)

    def __init__(self) -> None:
        """无参数，创建可滚动的提示词面板，等待控制器读取本地数据，无返回值。"""
        super().__init__(objectName="prompts")
        self.items: list[QuickPrompt] | None = None
        self.dialog: PromptDialog | None = None
        setup_prompts(self)
        self.add.clicked.connect(lambda: self.open_editor())
        self.manage.toggled.connect(self._render)
        self.add.setEnabled(False)
        self.manage.hide()

    def show_items(self, items: list[QuickPrompt]) -> None:
        """按已读取或成功写入的提示词刷新面板，关闭已提交的表单，无返回值。"""
        self.items = items
        self.add.setEnabled(True)
        if self.dialog:
            self.dialog.accept()
        if not items and self.manage.isChecked():
            self.manage.setChecked(False)
        else:
            self._render()

    def show_error(self, message: str) -> None:
        """在当前表单或列表中显示读写错误，保留未保存的输入，无返回值。"""
        if self.dialog:
            self.dialog.setEnabled(True)
            self.dialog.message.setText(message)
            self.dialog.content.setFocus()
        else:
            self.message.setText(message)
            self.message.show()
            self.ensureWidgetVisible(self.message)

    def _render(self) -> None:
        """无参数，按当前编辑状态刷新序号和操作，不修改已保存内容，无返回值。"""
        editing = self.manage.isChecked()
        items = self.items or []
        self.count.setText(f"{len(items)} 项" + (" · 点击标题修改" if editing else ""))
        self.manage.setVisible(bool(items))
        self.manage.setText(" 完成编辑" if editing else " 编辑提示词")
        self.manage.setIcon(icon("check" if editing else "edit", "#121318"))
        self.message.setText("" if items else "暂无提示词，点击上方「新增提示词」开始。")
        self.message.setVisible(not items)
        while self.rows.count():
            self.rows.takeAt(0).widget().deleteLater()
        for index, prompt in enumerate(items):
            row = PromptRow(index + 1, prompt, editing)
            if editing:
                row.clicked.connect(partial(self.open_editor, index))
                row.more.clicked.connect(partial(self.confirm_delete, index))
            else:
                row.clicked.connect(partial(self.selected.emit, prompt.content))
                row.more.clicked.connect(partial(self.show_menu, index, row.more))
            self.rows.addWidget(row)

    def show_menu(self, index: int, button: QPushButton) -> None:
        """在指定条目的操作按钮下弹出编辑和删除菜单，无返回值。"""
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction("编辑提示词", partial(self.open_editor, index))
        menu.addAction("删除提示词", partial(self.confirm_delete, index))
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def open_editor(self, index: int | None = None) -> None:
        """按可选下标打开编辑框，省略下标时新增，无返回值。"""
        prompt = self.items[index] if index is not None else None
        self.dialog = PromptDialog(self, prompt)
        self.dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.dialog.saved.connect(partial(self._save, index))
        self.dialog.finished.connect(self._editor_closed)
        self.dialog.open()

    def _editor_closed(self) -> None:
        """无参数，释放已关闭的编辑框引用，无返回值。"""
        self.dialog = None

    def _save(self, index: int | None, prompt: QuickPrompt) -> None:
        """按可选下标替换或追加新提示词，将候选列表交给控制器，无返回值。"""
        items = self.items.copy()
        if index is None:
            items.append(prompt)
        else:
            items[index] = prompt
        self.dialog.setEnabled(False)
        self.save_requested.emit(items)

    def confirm_delete(self, index: int) -> None:
        """对指定行逐次确认，仅在明确同意后请求保存删除结果，无返回值。"""
        box = QMessageBox(self)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setWindowTitle("删除提示词")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"确定删除「{self.items[index].title}」吗？")
        remove = box.addButton("删除", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)

        def decide() -> None:
            """无参数，只对本次确认的删除提交新列表，无返回值。"""
            if box.clickedButton() == remove:
                self.save_requested.emit(self.items[:index] + self.items[index + 1:])

        box.finished.connect(decide)
        box.open()
