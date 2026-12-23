"""处理终端输入，在后台运行任务并展示结果。"""

import asyncio
from concurrent.futures import CancelledError
from threading import Event

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, Static

from coding_agent.session.manager import SessionManager
from coding_agent.session.store import SessionError
from tui import brand
from tui.approval import ApprovalScreen

# Textual 用占位符的第一个字符绘制光标，给它留一格并隔开中文提示。
PROMPT = "  输入任务，/sessions 查看历史会话"


def question_text(prompt: str) -> Text:
    return Text.assemble(("❯  ", "#ff5266"), prompt)


class Answer(Static):
    """保留模型原文，按可用列宽为围栏代码块铺满底色。"""

    def render(self) -> Text:
        answer = str(self.content)
        if "```" not in answer:
            return Text(answer)
        text = Text()
        code = False
        for line in answer.splitlines():
            if line.lstrip().startswith("```"):
                code = not code
                continue
            if code:
                block = Text(" " + line, style="#f8e9d3 on #252931")
                block.pad_right(max(0, self.content_size.width - block.cell_len))
                text.append(block)
            else:
                text.append(line)
            text.append("\n")
        text.remove_suffix("\n")
        return text


class EasyCodeApp(App[None]):
    """管理单个任务的输入、运行提示和结果展示。"""
    TITLE = "EasyCode - AI Coding Terminal"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        Binding("tab", "toggle_mode", "切换读写模式", priority=True),
        Binding("ctrl+k", "new_task", "新会话", priority=True),
        Binding("ctrl+r", "clear_output", "清屏", priority=True),
        Binding("pageup", "page(-1)", "上翻", priority=True),
        Binding("pagedown", "page(1)", "下翻", priority=True),
        Binding("ctrl+c", "cancel_task", "取消任务", priority=True),
        Binding("ctrl+q", "quit", "退出", priority=True),
    ]

    def __init__(self, manager: SessionManager):
        super().__init__()
        self.manager = manager
        self.writable = False
        self.pending_approval: asyncio.Future[bool] | None = None
        self.cancel_event: Event | None = None

    def compose(self) -> ComposeResult:
        """欢迎页居中排列，提交后展开回答区并保留同一个输入框。"""
        with Vertical(id="panel"):
            with Vertical(id="welcome"):
                with Horizontal(id="brand"):
                    yield brand.mascot()
                    yield Static(brand.PIXEL_TITLE, id="wordmark")
                    yield Static(brand.SMALL_TITLE, id="small-logo")
                    yield Static(brand.TITLE, id="title")
                yield Static("解放双手，Coding 只需一杯奶茶的时间。", id="tagline")
            with Horizontal(id="heading"):
                yield Static(brand.TITLE, id="name")
                yield Static(id="session", markup=False)
                yield Static(id="status")
            with VerticalScroll(id="output"):
                yield Vertical(id="history")
                yield Static(id="question", markup=False)
                yield Vertical(id="receipts")
                yield Answer("", id="result", markup=False)
            with Horizontal(id="composer"):
                yield Static("❯", id="arrow")
                yield Input(placeholder=PROMPT, select_on_focus=False)
            with Horizontal(id="permissions"):
                yield Static(id="mode")
                yield Static(Text.assemble((" · ", "#bcb4b1"), "DeepSeek"), id="model")
                yield Static("Tab 切换", id="mode-hint")

    def on_mount(self) -> None:
        """悬停显示模型标识，启动时直接接受输入。"""
        self.query_one("#model").tooltip = "deepseek-flash"
        self._show_mode()
        self.query_one(Input).focus()

    def _show_mode(self) -> None:
        mode = self.query_one("#mode", Static)
        mode.update("可写" if self.writable else "只读")
        mode.set_class(self.writable, "writable")
        mode.tooltip = "可直接编辑和新建文件，运行测试需确认" if self.writable else "仅查找和读取文件"

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # 审批弹窗中让 Tab 继续在拒绝和允许按钮之间移动。
        if action == "toggle_mode":
            return self.cancel_event is None and not isinstance(self.screen, ApprovalScreen)
        return super().check_action(action, parameters)

    @on(events.Click, "#mode")
    @on(events.Click, "#mode-hint")
    def action_toggle_mode(self) -> None:
        if self.cancel_event is not None:
            return
        self.writable = not self.writable
        self._show_mode()
        self.query_one(Input).focus()

    def on_resize(self, event: events.Resize) -> None:
        """宽度跟随窗口，矮屏先收起装饰，保留输入和提交。"""
        width, height = event.size
        screen = self.default_screen
        screen.set_class(height < 22 or width < 64, "compact")
        screen.set_class(height < 14 or width < 37, "mini")
        screen.set_class(width >= 84 and height >= 16, "wide")
        screen.set_class(width < 54 or height < 13, "small_title")

    def action_page(self, direction: int) -> None:
        """翻页时保留输入焦点和草稿光标。"""
        output = self.screen.query_one(VerticalScroll)
        if output.display:
            output.scroll_relative(y=direction * max(1, output.size.height - 1), animate=False)

    @on(events.Click, "#arrow")
    @on(events.Click, "#model")
    def focus_prompt(self) -> None:
        self.query_one(Input).focus()

    def action_clear_output(self) -> None:
        """清屏只影响展示，保留当前会话和尚未提交的草稿。"""
        field = self.query_one(Input)
        if field.disabled:
            return
        self.query_one("#question", Static).update("")
        self.query_one("#result", Static).update("")
        self.screen.remove_class("working", "done")
        field.placeholder = PROMPT
        self.query_one("#status", Static).update("")
        self.query_one("#history").remove_children()
        self.query_one("#receipts").remove_children()
        field.focus()

    async def action_new_task(self) -> None:
        """创建成功后才清空原会话的展示和草稿。"""
        field = self.query_one(Input)
        if field.disabled:
            return
        field.disabled = True
        try:
            await self.manager.create()
        except SessionError as exc:
            self.notify(str(exc), severity="error")
            return
        finally:
            field.disabled = False
            field.focus()
        field.value = ""
        self._show_session()
        self.action_clear_output()

    def _show_session(self) -> None:
        session = self.manager.current
        self.query_one("#session", Static).update(session.id if session else "")

    async def _session_command(self, prompt: str) -> None:
        """本地命令不发给模型，也不写入任何一轮消息。"""
        parts = prompt.split()
        result = self.query_one("#result", Static)
        status = self.query_one("#status", Static)
        if parts == ["/sessions"]:
            sessions = await self.manager.list_sessions()
            lines = [f"{s.id}  {s.title or '新会话'}" for s in sessions]
            lines.append("\n输入 /resume <会话编号> 恢复会话，Ctrl+K 新建会话。" if lines else "当前工作区还没有会话。")
            result.update("\n".join(lines))
            status.update("历史会话")
        elif parts[0] == "/resume" and len(parts) == 2:
            session = await self.manager.switch(parts[1])
            history = self.query_one("#history")
            await history.remove_children()
            messages = await self.manager.get_history()
            # 恢复界面时只展示提问和最终回答，工具输出留在模型上下文中。
            widgets = []
            for message in messages:
                if message["role"] == "user":
                    widgets.append(Static(question_text(message["content"]), classes="past-question"))
                elif message["role"] == "assistant" and not message.get("tool_calls"):
                    widgets.append(Answer(message["content"], markup=False, classes="past-answer"))
            if widgets:
                await history.mount(*widgets)
            skipped = len(session.run_ids) - len(widgets) // 2
            result.update(f"有 {skipped} 轮未加入上下文，已完成的操作不会撤销。" if skipped > 0 else "")
            self.query_one("#question", Static).update("")
            status.update("已恢复")
            self.query_one("#output", VerticalScroll).scroll_end(animate=False)
        else:
            raise SessionError("请输入 /sessions 或 /resume <会话编号>")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        """忽略空输入和重复提交，锁定输入框后启动后台任务。"""
        prompt = event.value.strip()
        if not prompt or self.cancel_event is not None or event.input.disabled:
            return
        event.input.disabled = True
        question = self.query_one("#question", Static)
        result = self.query_one("#result", Static)
        if self.screen.has_class("done"):
            await self.query_one("#history").mount(
                Static(question.content, markup=False, classes="past-question"),
                Answer(result.content, markup=False, classes="past-answer"),
            )
        self.query_one("#receipts").remove_children()
        self.screen.remove_class("done")
        self.screen.add_class("working")
        event.input.value = ""
        question.update(question_text(prompt))
        result.update("")
        question.scroll_visible(animate=False, top=True)
        if prompt.split(maxsplit=1)[0] in ("/sessions", "/resume"):
            try:
                await self._session_command(prompt)
            except SessionError as exc:
                self.query_one("#status", Static).update("会话操作失败")
                result.update(str(exc))
                event.input.value = prompt
            finally:
                self._show_session()
                event.input.disabled = False
                event.input.focus()
            return
        self.cancel_event = Event()
        self.query_one("#mode-hint", Static).update("模式已锁定")
        event.input.placeholder = "  正在处理… Ctrl+C 取消任务"
        self.query_one("#status", Static).update("运行中…")
        self.submit_task(event.value, self.cancel_event)

    def show_tool(self, name: str, detail: str, success: bool) -> None:
        """只显示工具实际执行过的记录，路径按纯文本处理。"""
        mark = "✓" if success else "×"
        receipt = Static(f"{mark}  {name}   {detail}", markup=False, classes="receipt" if success else "receipt failed")
        self.query_one("#receipts").mount(receipt)

    async def request_approval(self, preview: str) -> bool:
        """每次弹窗独立等待一个决定，迟到的回调不能批准后续操作。"""
        if not self.is_running or self.cancel_event is None or self.cancel_event.is_set():
            raise CancelledError
        decision = asyncio.get_running_loop().create_future()
        self.pending_approval = decision

        def finish(allowed: bool | None) -> None:
            if not decision.done():
                decision.set_result(allowed is True)

        try:
            self.push_screen(ApprovalScreen(preview), finish)
            return await decision
        finally:
            self.pending_approval = None

    def _signal_cancel(self) -> None:
        if self.cancel_event is not None:
            self.manager.cancel()
            # 提交后若 Textual 尚未调度 run，也要拦住首次请求。
            self.cancel_event.set()
        if self.pending_approval is not None:
            self.pending_approval.cancel()

    def action_cancel_task(self) -> None:
        """只通知任务停止，等 Runner 返回后再解锁输入。"""
        if self.cancel_event is None or self.cancel_event.is_set():
            return
        self._signal_cancel()
        if isinstance(self.screen, ApprovalScreen):
            self.screen.dismiss(False)
        self.query_one("#status", Static).update("正在取消…")
        self.query_one(Input).placeholder = "  等待当前操作结束…"

    def on_unmount(self) -> None:
        self._signal_cancel()

    @work
    async def submit_task(self, prompt: str, cancel_event: Event) -> None:
        """界面、工具通知和审批共用同一事件循环。"""
        field = self.query_one(Input)
        result = self.query_one("#result", Static)
        status = self.query_one("#status", Static)

        try:
            outcome = await self.manager.send_message(
                prompt.strip(), on_tool=self.show_tool, approve=self.request_approval if self.writable else None,
                direct_write=self.writable, cancel_event=cancel_event,
            )
        except SessionError as exc:
            status.update("会话操作失败")
            result.update(str(exc))
            field.value = prompt
            return
        finally:
            self.cancel_event = None
            self._show_session()
            self.query_one("#mode-hint", Static).update("Tab 切换")
            field.placeholder = "  继续输入任务"
            field.disabled = False
            field.focus()
        notice = "\n已完成的操作不会撤销，请先核对工作区。" if self.writable else ""
        if outcome.status == "success":
            self.screen.add_class("done")
            status.update("已完成")
            result.update(outcome.result)
            if outcome.reason:
                self.notify(f"{outcome.reason}\nrun_id={outcome.run_id}", severity="warning")
        elif outcome.status == "cancelled":
            status.update("已取消")
            result.update(f"{outcome.reason}{notice}\nrun_id={outcome.run_id}")
        else:
            status.update("失败 · Enter 重试")
            result.update(f"运行失败：{outcome.reason}{notice}\nrun_id={outcome.run_id}")
            field.value = prompt
