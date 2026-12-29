"""在宿主事件循环调度会话操作，审批与取消只作用于当前任务。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from concurrent.futures import CancelledError
from functools import partial
from typing import TYPE_CHECKING

from coding_agent.run_log import log_unexpected
from coding_agent.runner import RunOptions
from coding_agent.session import SessionError
from coding_agent.session.manager import SessionManager
from gui.prompts import QuickPrompt, load_prompts, save_prompts

if TYPE_CHECKING:
    from gui.views.window import MainWindow


class Controller:
    def __init__(self, view: MainWindow, manager: SessionManager) -> None:
        """连接窗口发出的操作与会话管理器，无返回值。"""
        self.view = view
        self.manager = manager
        self.prompt_file = manager.store.root.parent / "prompts.json"
        self.task: asyncio.Task[None] | None = None
        self.options: RunOptions | None = None
        self.pending_approval: asyncio.Future[bool] | None = None
        self.closing = False
        view.submitted.connect(self.submit)
        view.prompts.save_requested.connect(self.request_prompt_save)
        view.create_requested.connect(self.create)
        view.refresh_requested.connect(self.refresh)
        view.resume_requested.connect(self.resume)
        view.cancel.connect(self.cancel)
        view.clear_requested.connect(self.clear)
        view.closing.connect(self.close)

    def submit(self, prompt: str, writable: bool) -> None:
        """处理输入的本地命令或按锁定的权限提交任务，无返回值。"""
        prompt = prompt.strip()
        if not prompt or self.task or self.closing:
            return
        if self._handle_command(prompt):
            return

        self.options = RunOptions(
            on_tool=self.view.show_tool,
            approve=self.approve if writable else None,
            direct_write=writable,
        )
        self.view.begin_run(prompt)
        self._start(partial(self._send, prompt, self.options), draft=prompt)

    def _handle_command(self, prompt: str) -> bool:
        """解析输入并调度会话命令，返回是否已处理该输入。"""
        parts = prompt.split(maxsplit=2)
        if parts == ["/sessions"]:
            self.view.clear_search()
            self._start(partial(self._refresh, listing=True))
        elif parts[0] == "/resume" and len(parts) == 2:
            self.resume(parts[1])
        elif parts[0] in ("/sessions", "/resume"):
            self.view.show_command_hint()
        else:
            return False
        return True

    def _start(self, action: Callable[[], Awaitable[None]], *, draft: str = "") -> None:
        """调度所选操作前同步锁定界面，保留可恢复的草稿，无返回值。"""
        if self.task or self.closing:
            return
        self.view.set_busy(True, running=self.options is not None)
        self.task = asyncio.create_task(self._perform(action, draft))

    async def _perform(self, action: Callable[[], Awaitable[None]], draft: str) -> None:
        """等待操作收尾，按异常类型提示并按需恢复草稿，最后解锁或关闭，无返回值。"""
        try:
            await action()
        except SessionError as exc:
            self.view.show_notice(str(exc), error=True, draft=draft)
        except Exception as exc:
            log_unexpected(logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": "-"}), exc)
            self.view.show_notice("界面操作失败，请查看本地日志并核对工作区。", error=True)
        finally:
            self.task = None
            self.options = None
            self.view.set_busy(False)
            if self.closing:
                self.view.close()

    async def _send(self, prompt: str, options: RunOptions) -> None:
        """按提问和选项执行任务，展示已落盘的结果，后续刷新失败不重放操作，无返回值。"""
        outcome = await self.manager.send_message(prompt, options)
        self.options = None
        if self.manager.current is not None:
            self.view.set_session_title(self.manager.current)
        self.view.show_result(outcome, prompt, options.direct_write)
        if self.closing:
            return
        if outcome.status == "success":
            try:
                tokens, covered = await self.manager.get_usage()
                self.view.show_usage(tokens, covered)
            except SessionError:
                self.view.show_notice("本轮已完成，暂时无法读取上下文用量。")
        await self._refresh()

    def refresh(self) -> None:
        """无参数，重置搜索并刷新导航，无返回值。"""
        if not self.task:
            self.view.clear_search()
            self._start(self._refresh)

    def request_prompt_save(self, items: list[QuickPrompt]) -> None:
        """把候选提示词列表交给当前事件循环保存，无返回值。"""
        self._start(partial(self._save_prompts, items))

    async def _save_prompts(self, items: list[QuickPrompt]) -> None:
        """把列表写到本地，成功后再更新展示，失败时保留原有数据，无返回值。"""
        try:
            await asyncio.to_thread(save_prompts, self.prompt_file, items)
        except (OSError, ValueError):
            self.view.prompts.show_error("保存失败，请检查 .easycode 目录的写入权限。")
            return
        self.view.prompts.show_items(items)

    async def _refresh(self, listing: bool = False) -> None:
        """首次读取提示词并刷新会话，按需在聊天区列出会话，失败时保留已有回答，无返回值。"""
        if self.view.prompts.items is None:
            try:
                items = await asyncio.to_thread(load_prompts, self.prompt_file)
            except (OSError, ValueError):
                self.view.prompts.show_error("无法读取 .easycode/prompts.json。请检查文件后刷新会话。")
            else:
                self.view.prompts.show_items(items)
        try:
            sessions = await self.manager.list_sessions()
        except SessionError as exc:
            self.view.show_notice(str(exc), error=listing)
            return
        self.view.show_navigation(sessions, self.manager.current, listing=listing)

    def clear(self) -> None:
        """无参数，空闲时只清屏，保留上下文，无返回值。"""
        if not self.task:
            self.view.clear_transcript()

    def create(self) -> None:
        """无参数，安排新建会话，无返回值。"""
        self._start(self._create)

    async def _create(self) -> None:
        """无参数，创建成功后才重置视图并刷新列表，无返回值。"""
        session = await self.manager.create()
        self.view.reset_session(session)
        await self._refresh()

    def resume(self, session_id: str) -> None:
        """按会话编号安排恢复，无返回值。"""
        self._start(partial(self._resume, session_id))

    async def _resume(self, session_id: str) -> None:
        """切换到指定会话并分批展示已验证的问答，无返回值。"""
        snapshot = await self.manager.switch(session_id)
        await self.view.show_session(snapshot)
        await self._refresh()

    async def approve(self, preview: str) -> bool:
        """异步等待本次预览的用户选择，只有明确允许才返回真。"""
        if self.options is None or self.options.cancel_event.is_set():
            raise CancelledError
        decision = asyncio.get_running_loop().create_future()
        self.pending_approval = decision

        def decide(allowed: bool) -> None:
            """仅接收当前弹窗的选择，忽略取消后的迟到回调，无返回值。"""
            if not decision.done():
                decision.set_result(allowed)

        allowed = None
        try:
            self.view.open_approval(preview, decide)
            allowed = await decision
            return allowed
        finally:
            self.pending_approval = None
            self.view.close_approval(allowed)

    def cancel(self) -> None:
        """无参数，取消模型和待审批的等待，保留提交任务直到会话收尾，无返回值。"""
        if self.options is None or self.options.cancel_event.is_set():
            return
        self.manager.cancel()
        # 刚排队的任务还没有进入管理器，仍须记录这次取消。
        self.options.cancel_event.set()
        if self.pending_approval is not None:
            self.pending_approval.cancel()
        self.view.show_cancelling()

    def close(self) -> None:
        """无参数，请求结束当前操作，在落盘与进程回收后关闭窗口，无返回值。"""
        self.closing = True
        self.cancel()
