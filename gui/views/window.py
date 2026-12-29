"""接收用户意图并将会话和运行结果渲染到三栏视图。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QResizeEvent, QShortcut, QTextCursor
from PySide6.QtWidgets import QDialog, QMenu, QWidget

from gui.layouts.workspace import setup_workspace
from gui.styles.theme import icon, status_text
from gui.views.approval import ApprovalDialog
from gui.views.chat import PromptEditor, Transcript
from gui.views.details import RunDetails
from gui.views.prompts import PromptPanel
from gui.views.sidebar import Sessions

if TYPE_CHECKING:
    from coding_agent.runner import RunOutcome
    from coding_agent.session.model import Session, SessionSnapshot

NARROW_WIDTH = 960
SHORTCUTS = "Enter 发送，Shift + Enter 换行，Ctrl + / 打开命令"
RUNNING = "运行中 · Ctrl+C 取消"


class MainWindow(QWidget):
    submitted = Signal(str, bool)
    create_requested = Signal()
    refresh_requested = Signal()
    resume_requested = Signal(str)
    clear_requested = Signal()
    closing = Signal()
    cancel = Signal()

    def __init__(self, workspace: Path, model_name: str, input_budget: int) -> None:
        """按工作区、模型名称和可用预算装配视图，无返回值。"""
        super().__init__(objectName="workspace")
        self.status = "就绪"
        self.project = workspace.name or str(workspace)
        self.heading = self.project
        self.input_budget = input_budget
        self.dialog: ApprovalDialog | None = None
        self.sessions = Sessions(workspace)
        self.details = RunDetails()
        self.prompts = PromptPanel()
        self.chat = Transcript()
        self.editor = PromptEditor()
        setup_workspace(self, workspace, model_name)
        self._connect_actions()
        self.show_usage(0, 0)
        self.set_mode(self.mode.isChecked())
        self.set_busy(False)
        self.update_title()

    def _connect_actions(self) -> None:
        """无参数，连接局部控件行为和面向控制器的操作信号，无返回值。"""
        self.splitter.splitterMoved.connect(self._sync_panels)
        self.editor.submitted.connect(self._send_or_cancel)
        self.send.clicked.connect(self._send_or_cancel)
        self.sessions.create.clicked.connect(self.create_requested.emit)
        self.sessions.refresh.clicked.connect(self.refresh_requested.emit)
        self.sessions.selected.connect(self.resume_requested.emit)
        self.folder.clicked.connect(self.search_sessions)
        self.toggle.clicked.connect(lambda checked: self.show_panel(self.details if checked else None))
        self.prompt_button.clicked.connect(lambda checked: self.show_panel(self.prompts if checked else None))
        self.details.collapse.clicked.connect(lambda: self.show_panel(None))
        self.prompts.selected.connect(self.fill_prompt)
        self.mode.toggled.connect(self.set_mode)
        self.editor.toggle_mode.connect(self.mode.click)
        self.editor.page.connect(self.chat.page)
        self.sessions.commands.clicked.connect(self.show_commands)
        self.cancel_key = QShortcut(QKeySequence("Ctrl+C"), self, activated=self.cancel.emit)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.sessions.create.click)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.clear_requested.emit)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+/"), self, activated=self.show_commands)

    def show_panel(self, panel: QWidget | None) -> None:
        """显示指定右栏或收起，窄窗口只显示一个侧栏，无返回值。"""
        self.sessions.setVisible(panel is None or self.width() >= NARROW_WIDTH)
        if panel is not None:
            self.right.setCurrentWidget(panel)
        self.right.setVisible(panel is not None)
        # 先让 Qt 恢复隐藏前的宽度，只有手动拖到边缘的侧栏才需要主动拉开。
        self.splitter.refresh()
        if panel is not None and not self.splitter.sizes()[2]:
            self.splitter.moveSplitter(self.splitter.width() - self.right.minimumWidth(), 2)
        self._sync_panels()

    def _sync_panels(self) -> None:
        """无参数，按分栏实际宽度同步右栏按钮和标题，无返回值。"""
        # 拖至边缘时 Qt 将侧栏宽度置零，但控件仍然是可见状态。
        panel = self.right.currentWidget() if self.splitter.sizes()[2] else None
        self.toggle.setChecked(panel is self.details)
        self.prompt_button.setChecked(panel is self.prompts)
        self.update_title()

    def search_sessions(self) -> None:
        """无参数，在窄窗口先恢复会话侧栏，再聚焦搜索框，无返回值。"""
        if self.sessions.isHidden():
            self.show_panel(None)
        if not self.splitter.sizes()[0]:
            self.splitter.moveSplitter(self.sessions.minimumWidth(), 1)
        self.sessions.search.setFocus()

    def fill_prompt(self, content: str) -> None:
        """用提示词正文替换草稿，支持撤销，不发出提交信号，无返回值。"""
        if self.busy:
            return
        cursor = self.editor.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(content)
        self.editor.setTextCursor(cursor)
        if self.width() < NARROW_WIDTH:
            self.show_panel(None)
        self.editor.setFocus()

    def _send_or_cancel(self) -> None:
        """无参数，提交输入和当前权限或请求取消正在运行的任务，无返回值。"""
        if self.busy:
            self.cancel.emit()
        else:
            self.submitted.emit(self.editor.toPlainText(), self.mode.isChecked())

    def set_mode(self, writable: bool) -> None:
        """按可写标志更新权限提示并保留草稿光标，无返回值。"""
        self.mode.setText("可写" if writable else "只读")
        self.mode.setIcon(icon("edit" if writable else "lock"))
        self.mode.setToolTip("直接编辑和新建文件，测试需逐次确认" if writable else "仅查找和读取文件，Tab 切换模式")
        self.editor.setFocus()

    def show_commands(self) -> None:
        """弹出可直接调用的本地命令，无参数，无返回值。"""
        if self.busy:
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction("新建会话\tCtrl+K", self.sessions.create.click)
        menu.addAction("清屏并保留上下文\tCtrl+R", self.clear_requested.emit)
        menu.addAction("切换读写模式\tTab", self.mode.click)
        menu.addSeparator()
        menu.addAction("刷新历史会话\t/sessions", self.sessions.refresh.click)
        menu.addAction("搜索并恢复会话\t/resume", self.search_sessions)
        menu.addAction("退出\tCtrl+Q", self.close)
        menu.adjustSize()
        menu.popup(self.editor.mapToGlobal(self.editor.rect().topLeft()) - menu.rect().bottomLeft())

    def set_status(self, text: str) -> None:
        """按状态文字更新侧栏和折叠时仍可见的提示，无返回值。"""
        self.status = text
        self.details.status.setText(status_text(text))
        self.hint.setText(text if self.busy else f"{text}   ·   {SHORTCUTS}")
        self.hint.setVisible(text != "就绪")

    def set_busy(self, busy: bool, running: bool = False) -> None:
        """根据操作和运行标志锁定会话及输入区，仅在任务期间启用取消，无返回值。"""
        self.busy = busy
        for widget in (self.sessions, self.prompts, self.folder, self.editor, self.mode):
            widget.setEnabled(not busy)
        self.cancel_key.setEnabled(running)
        self.send.setEnabled(not busy or running)
        self.send.setIcon(icon("stop" if running else "arrow"))
        self.send.setToolTip("取消任务  Ctrl+C" if running else "发送  Enter")
        self.send.setAccessibleName("取消任务" if running else "发送")
        if not busy:
            self.editor.setFocus()
            self.set_status(self.status)

    def update_title(self) -> None:
        """按当前宽度截短工作区和标题，完整内容保留在悬浮提示，无参数，无返回值。"""
        title = self.title.fontMetrics().elidedText(self.heading, Qt.TextElideMode.ElideMiddle, self.title.width())
        self.title.setText(title)
        width = min(136, self.pages.width() - 320)
        name = self.folder.fontMetrics().elidedText(self.project, Qt.TextElideMode.ElideMiddle, width)
        self.folder.setText(name.replace("&", "&&") if width >= 45 else "")

    def resizeEvent(self, event: QResizeEvent) -> None:
        """接收窗口尺寸变化，小窗口自动收起详情，无返回值。"""
        super().resizeEvent(event)
        if self.width() >= NARROW_WIDTH:
            self.sessions.show()
        elif not event.oldSize().isValid() or event.oldSize().width() >= NARROW_WIDTH:
            self.show_panel(None)
            return
        self.update_title()

    def closeEvent(self, event: QCloseEvent) -> None:
        """接收关闭请求，等待控制器保存会话并回收进程后才关闭，无返回值。"""
        if self.busy:
            event.ignore()
            self.closing.emit()
        else:
            event.accept()

    def clear_transcript(self) -> None:
        """无参数，清屏并保留当前会话用量和草稿，无返回值。"""
        self.chat.clear()
        self.pages.setCurrentIndex(0)
        self.details.reset_run()
        self.set_status("就绪")
        self.editor.setFocus()

    def show_navigation(self, sessions: list[Session], current: Session | None, *, listing: bool = False) -> None:
        """刷新会话导航和选中行，可选在聊天区列出所有编号，无返回值。"""
        self.sessions.populate(sessions, current)
        if listing:
            self.editor.clear()
            self.pages.setCurrentWidget(self.chat)
            self.chat.session_list([f"{s.id}    {s.title or '新会话'}" for s in sessions])
            self.set_status("历史会话")

    def clear_search(self) -> None:
        """无参数，重置会话过滤并显示所有项目会话，无返回值。"""
        self.sessions.search.clear()

    def set_session_title(self, session: Session) -> None:
        """按当前会话刷新标题与编号，侧栏刷新失败也保持正确指向，无返回值。"""
        name = " ".join(session.title.split()) or "新会话"
        self.heading = f"{self.project}   /   {name}"
        self.title.setToolTip(f"{escape(name)}\n{session.id}")
        self.update_title()

    def reset_session(self, session: Session) -> None:
        """切换到指定会话时清理旧的问答、草稿和用量，无返回值。"""
        self.clear_transcript()
        self.set_session_title(session)
        self.clear_search()
        self.editor.clear()
        self.show_usage(0, 0)

    async def show_session(self, snapshot: SessionSnapshot) -> None:
        """分批渲染已恢复的问答和用量，长历史期间让出事件循环，无返回值。"""
        self.reset_session(snapshot.session)
        self.show_usage(snapshot.tokens, snapshot.compacted_until)
        if snapshot.turns or snapshot.skipped:
            self.pages.setCurrentWidget(self.chat)
        for index, (question, answer) in enumerate(snapshot.turns, 1):
            self.chat.question(question, live=False)
            self.chat.answer(answer, live=False)
            if index % 12 == 0:
                await asyncio.sleep(0)
        if snapshot.skipped:
            self.chat.notice(f"有 {snapshot.skipped} 轮未加入上下文，已完成的操作不会撤销。")
        self.details.record("已恢复会话")
        self.set_status("已恢复")
        self.chat.scroll_end()

    def show_usage(self, tokens: int, covered: int) -> None:
        """按已提交的会话估算和摘要覆盖条数刷新进度条，无返回值。"""
        self.details.show_usage(tokens, self.input_budget, covered)

    def show_command_hint(self) -> None:
        """无参数，提示正确的本地命令格式并保留输入，无返回值。"""
        self.hint.setText("请输入 /sessions 或 /resume <会话编号>")
        self.hint.show()

    def show_notice(self, text: str, *, error: bool = False, draft: str = "") -> None:
        """展示提示文字，操作失败时标出失败并按需恢复草稿，无返回值。"""
        self.pages.setCurrentWidget(self.chat)
        self.chat.notice(text)
        if error:
            self.set_status("失败")
        if draft:
            self.editor.setPlainText(draft)

    def begin_run(self, prompt: str) -> None:
        """展示本轮提问并清空上一轮工具记录，无返回值。"""
        self.editor.clear()
        self.pages.setCurrentWidget(self.chat)
        self.details.reset_run()
        self.chat.question(prompt)
        self.set_status(RUNNING)
        self.details.record("提交任务")

    def show_tool(self, name: str, detail: str, success: bool) -> None:
        """在聊天与详情区同步展示工具名称、说明和状态，无返回值。"""
        self.chat.add_tool(name, detail, success)
        self.details.add_tool(name, detail, success)
        self.details.record(name + (" 完成" if success else " 失败"))

    def show_result(self, outcome: RunOutcome, prompt: str, writable: bool) -> None:
        """按最终结果、原始输入和本轮权限显示回答或失败提示，无返回值。"""
        self.set_busy(True)
        status = {"success": "已完成", "cancelled": "已取消", "failed": "失败"}[outcome.status]
        self.details.run_id.setText(f"run_id\n{outcome.run_id}")
        self.set_status(status)
        for _ in range(outcome.compact_requests):
            self.show_tool("compact", "已登记压缩请求", True)
        self.details.record(status)
        if outcome.status == "success":
            self.chat.answer(outcome.result)
            if outcome.reason:
                self.chat.notice(f"{outcome.reason}\nrun_id={outcome.run_id}")
            return
        note = "\n已完成的操作不会撤销，请先核对工作区。" if writable else ""
        self.chat.notice(f"{outcome.reason or status}{note}\nrun_id={outcome.run_id}")
        if outcome.status == "failed":
            self.editor.setPlainText(prompt)

    def show_cancelling(self) -> None:
        """无参数，禁止重复取消，等待宿主收尾，无返回值。"""
        self.set_status("正在取消…")
        self.details.record("请求取消")
        self.send.setEnabled(False)

    def open_approval(self, preview: str, decide: Callable[[bool], None]) -> None:
        """打开非阻塞预览，把本次明确选择交给回调，无返回值。"""
        self.dialog = ApprovalDialog(preview, self)
        self.dialog.finished.connect(lambda code: decide(code == QDialog.DialogCode.Accepted))
        self.dialog.cancel_task.connect(self.cancel.emit)
        self.set_status("等待审批")
        self.details.record("请求审批")
        self.dialog.open()

    def close_approval(self, allowed: bool | None) -> None:
        """关闭本次弹窗并恢复焦点，取消时传空值且不记为拒绝，无返回值。"""
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
        if allowed is not None:
            self.activateWindow()
            self.details.record("允许一次" if allowed else "拒绝本次操作")
            self.set_status(RUNNING)
