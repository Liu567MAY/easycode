"""在同一个宿主事件循环里管理当前会话和单次提交。"""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event

from coding_agent.runner import AgentRunner, RunOutcome
from coding_agent.session.model import Session, now
from coding_agent.session.store import SessionError, SessionStore
from coding_agent.tools.approval import Approval
from coding_agent.tools.base import ToolNotice


class SessionManager:
    def __init__(self, runner: AgentRunner, store: SessionStore):
        self.runner = runner
        self.store = store
        self.current: Session | None = None
        self._busy = False
        self._cancel_event: Event | None = None

    @contextmanager
    def _operation(self) -> Iterator[None]:
        """从首次读盘到收尾都独占当前会话，不排队执行重复提交。"""
        if self._busy:
            raise SessionError("已有任务正在运行")
        self._busy = True
        try:
            yield
        except OSError:
            raise SessionError("无法读写本地会话文件") from None
        finally:
            self._busy = False

    async def create(self) -> Session:
        with self._operation():
            session = Session(workspace=str(self.store.workspace))
            await asyncio.to_thread(self.store.write_meta, session)
            self.current = session
            return session

    async def load(self, session_id: str) -> Session:
        """意外退出可能发生在追加历史和更新元数据之间，以落盘记录恢复运行编号。"""
        def restore() -> Session:
            session = self.store.read_meta(session_id)
            if session.status == "active":
                session.run_ids = [run.run_id for run in self.store.read_runs(session_id)]
                session.status = "waiting_for_input"
                self.store.write_meta(session)
            return session

        with self._operation():
            return await asyncio.to_thread(restore)

    async def switch(self, session_id: str) -> Session:
        self.current = await self.load(session_id)
        return self.current

    async def list_sessions(self) -> list[Session]:
        with self._operation():
            return await asyncio.to_thread(self.store.list_sessions)

    async def get_history(self) -> list[dict]:
        with self._operation():
            if self.current is None:
                return []
            return await asyncio.to_thread(self.store.read_messages, self.current.id)

    def cancel(self) -> None:
        self.runner.cancel()
        if self._cancel_event is not None:
            self._cancel_event.set()

    async def send_message(
        self,
        prompt: str,
        *,
        on_tool: ToolNotice | None = None,
        approve: Approval | None = None,
        direct_write: bool = False,
        cancel_event: Event | None = None,
    ) -> RunOutcome:
        with self._operation():
            session = self.current or Session(workspace=str(self.store.workspace))
            if not session.title:
                session.title = prompt[:40]
            session.status = "active"
            self._cancel_event = cancel_event or Event()
            try:
                await asyncio.to_thread(self.store.write_meta, session)
                self.current = session
                outcome = await self.runner.run(
                    prompt, session=session, store=self.store, on_start=session.run_ids.append,
                    on_tool=on_tool, approve=approve, direct_write=direct_write, cancel_event=self._cancel_event,
                )
            finally:
                session.status = "waiting_for_input"
                session.updated_at = now()
                self._cancel_event = None
            try:
                await asyncio.to_thread(self.store.write_meta, session)
            except (OSError, SessionError):
                logging.getLogger("easycode").warning("session meta update failed", extra={"run_id": outcome.run_id})
                # 运行记录已经提交，更新索引失败不能诱导用户重复执行任务。
                reason = (outcome.reason or "") + " 会话信息更新失败，请重新加载会话。"
                return RunOutcome(outcome.run_id, outcome.status, outcome.result, reason.strip())
            return outcome
