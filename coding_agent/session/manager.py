"""在同一个宿主事件循环里管理当前会话和单次提交。"""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event
from uuid import uuid4

from agent_core.context import Context
from coding_agent.run_log import log_unexpected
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

    def _read_failure(self, session: Session, exc: Exception | asyncio.CancelledError) -> RunOutcome:
        """读盘中断时尚无 Runner 编号，单独记录这次提交，不能带着空历史继续运行。"""
        run_id = uuid4().hex
        session.run_ids.append(run_id)
        if isinstance(exc, asyncio.CancelledError):
            return RunOutcome(run_id, "cancelled")
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
        if isinstance(exc, (OSError, SessionError)):
            log.warning("session history read failed")
        else:
            log_unexpected(log, exc)
        return RunOutcome(run_id, "failed", reason="无法读取会话历史")

    async def _save_run(self, session: Session, outcome: RunOutcome, added: list[dict]) -> RunOutcome:
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": outcome.run_id})
        try:
            await asyncio.to_thread(self.store.append_messages, session.id, outcome.run_id, outcome.status, added)
        except (OSError, SessionError):
            log.warning("session append failed status=%s", outcome.status)
            status = "cancelled" if outcome.status == "cancelled" else "failed"
            return RunOutcome(outcome.run_id, status, reason="会话保存失败，请先核对工作区，已完成的操作不会撤销")
        except Exception as exc:
            log_unexpected(log, exc)
            return RunOutcome(outcome.run_id, "failed", reason="保存会话时发生异常，请查看本地日志。")
        return outcome

    async def send_message(
        self,
        prompt: str,
        *,
        on_tool: ToolNotice | None = None,
        approve: Approval | None = None,
        direct_write: bool = False,
        cancel_event: Event | None = None,
    ) -> RunOutcome:
        """将提问、权限及回调交给 Runner，按取消信号收尾，保存原始增量后返回运行结果。"""
        with self._operation():
            if self.runner.workspace != self.store.workspace:
                raise SessionError("会话不属于当前工作区")
            session = self.current or Session(workspace=str(self.store.workspace))
            if not session.title:
                session.title = prompt[:40]
            session.status = "active"
            self._cancel_event = cancel_event or Event()
            outer_cancel = None
            context = Context()
            history_length = 0
            try:
                await asyncio.to_thread(self.store.write_meta, session)
                self.current = session
                try:
                    if not self._cancel_event.is_set():
                        context = await asyncio.to_thread(self.store.read_context, session)
                except asyncio.CancelledError as exc:
                    outer_cancel = exc
                    outcome = self._read_failure(session, exc)
                except Exception as exc:
                    outcome = self._read_failure(session, exc)
                else:
                    history_length = len(context.messages)
                    try:
                        outcome = await self.runner.run(
                            prompt, context=context, session_id=session.id, on_start=session.run_ids.append,
                            on_tool=on_tool, approve=approve, direct_write=direct_write, cancel_event=self._cancel_event,
                        )
                    except asyncio.CancelledError as exc:
                        # 宿主取消需继续向外传播，先保存本轮已经完成的工具操作。
                        outer_cancel = exc
                        outcome = RunOutcome(session.run_ids[-1], "cancelled")
                # Runner 忙时不会触发 on_start，不能给未执行的任务追加历史。
                if session.run_ids and session.run_ids[-1] == outcome.run_id:
                    added = context.messages[history_length:] or [{"role": "user", "content": prompt}]
                    outcome = await self._save_run(session, outcome, added)
            finally:
                session.status = "waiting_for_input"
                session.updated_at = now()
                self._cancel_event = None
            try:
                # 只有成功且已追加到历史的运行能推进摘要，失败和取消记录不会参与回放。
                if outcome.status == "success" and (
                    context.compacted_until != session.compacted_until or context.summary != session.summary
                ):
                    await asyncio.to_thread(self.store.write_meta, session, context)
                else:
                    await asyncio.to_thread(self.store.write_meta, session)
            except (OSError, SessionError):
                logging.getLogger("easycode").warning("session meta update failed", extra={"run_id": outcome.run_id})
                # 运行记录已经提交，更新索引失败不能诱导用户重复执行任务。
                reason = (outcome.reason or "") + " 会话信息更新失败，请重新加载会话。"
                outcome = RunOutcome(outcome.run_id, outcome.status, outcome.result, reason.strip())
            if outer_cancel is not None:
                raise outer_cancel
            return outcome
