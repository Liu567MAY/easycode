"""管理工作区会话，每次独占一轮提交，按原始消息、元数据的顺序落盘。"""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from threading import Event
from uuid import uuid4

from agent_core.compactor import Compactor
from agent_core.context import Context
from coding_agent.run_log import log_unexpected
from coding_agent.runner import AgentRunner, RunOptions, RunOutcome
from coding_agent.session import SessionError
from coding_agent.session.model import Session, SessionRun, SessionSnapshot
from coding_agent.session.store import SessionStore


@dataclass
class _Turn:
    """一次提交的原始消息起点和运行编号，仅在本轮收尾前有效。"""

    session: Session
    prompt: str
    context: Context = field(default_factory=Context)
    history_length: int = 0
    run_id: str | None = None

    def start(self, run_id: str) -> None:
        """登记接纳本轮的运行编号，无返回值。Runner 忙时不会调用此方法。"""
        self.run_id = run_id
        self.session.run_ids.append(run_id)

    def interrupted(self, exc: Exception | asyncio.CancelledError) -> RunOutcome:
        """按读取失败或外层取消异常返回本轮结果，必要时补建独立的运行编号。"""
        run_id = self.run_id or uuid4().hex
        if self.run_id is None:
            self.start(run_id)
        if isinstance(exc, asyncio.CancelledError):
            return RunOutcome(run_id, "cancelled")
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
        if isinstance(exc, (OSError, SessionError)):
            log.warning("session history read failed")
        else:
            log_unexpected(log, exc)
        return RunOutcome(run_id, "failed", reason="无法读取会话历史")

    def record(self, outcome: RunOutcome) -> SessionRun:
        """按运行结果返回本轮原始记录，首次请求前中止也保留提问。"""
        added = self.context.messages[self.history_length:]
        messages = added or [{"role": "user", "content": self.prompt}]
        return SessionRun(run_id=outcome.run_id, status=outcome.status, messages=messages)

    def summary_changed(self) -> bool:
        """无参数，返回当前摘要或覆盖边界是否与已保存版本不同。"""
        return (self.context.summary, self.context.compacted_until) != (
            self.session.summary, self.session.compacted_until,
        )


class SessionManager:
    def __init__(self, runner: AgentRunner, store: SessionStore) -> None:
        """绑定运行器与会话存储，无返回值。"""
        self.runner = runner
        self.store = store
        self.current: Session | None = None
        self._busy = False
        self._cancel_event: Event | None = None

    @contextmanager
    def _operation(self) -> Iterator[None]:
        """无参数，提供独占会话操作的范围，读写异常统一转为安全提示。"""
        if self._busy:
            raise SessionError("已有任务正在运行")
        if self.runner.workspace != self.store.workspace:
            raise SessionError("会话不属于当前工作区")
        self._busy = True
        try:
            yield
        except OSError:
            raise SessionError("无法读写本地会话文件") from None
        finally:
            self._busy = False
            self._cancel_event = None

    async def create(self) -> Session:
        """无参数，创建并切换到空白会话，返回已保存的会话。"""
        with self._operation():
            session = Session(workspace=str(self.store.workspace))
            await asyncio.to_thread(self.store.write_meta, session)
            self.current = session
            return session

    def _read_history(self, session: Session) -> tuple[Context, int]:
        """读取已提交的会话，返回校验后的上下文及不含系统提示和工具定义的用量。"""
        context = self.store.read_context(session)
        visible = Compactor.micro_compact(context)
        tokens = Compactor.estimate_tokens(visible, []) if visible else 0
        return context, tokens

    def _restore(self, session_id: str) -> SessionSnapshot:
        """读取指定会话，必要时从已追加的运行记录修复中断的元数据，返回会话快照。"""
        session = self.store.read_meta(session_id)
        if session.status == "active":
            session.run_ids = [run.run_id for run in self.store.read_runs(session_id)]
            session.status = "waiting_for_input"
            self.store.write_meta(session)
        context, tokens = self._read_history(session)
        return SessionSnapshot.from_history(session, context.messages, tokens, context.compacted_until)

    async def switch(self, session_id: str) -> SessionSnapshot:
        """按编号恢复会话并返回快照，历史与元数据都可用后再切换当前会话。"""
        with self._operation():
            snapshot = await asyncio.to_thread(self._restore, session_id)
            self.current = snapshot.session
            return snapshot

    async def list_sessions(self) -> list[Session]:
        """无参数，返回本工作区可用的会话列表。"""
        with self._operation():
            return await asyncio.to_thread(self.store.list_sessions)

    async def get_history(self) -> list[dict]:
        """无参数，返回当前会话可回放的完整消息，保留原始协议。"""
        with self._operation():
            if self.current is None:
                return []
            return await asyncio.to_thread(self.store.read_messages, self.current.id)

    async def get_usage(self) -> tuple[int, int]:
        """无参数，返回当前会话已提交的用量估算和有效摘要覆盖条数。"""
        with self._operation():
            if self.current is None:
                return 0, 0
            context, tokens = await asyncio.to_thread(self._read_history, self.current)
            return tokens, context.compacted_until

    def cancel(self) -> None:
        """无参数，先通知运行器中断模型请求，再覆盖进入运行器前的等待，无返回值。"""
        self.runner.cancel()
        if self._cancel_event is not None:
            self._cancel_event.set()

    async def send_message(self, prompt: str, options: RunOptions | None = None) -> RunOutcome:
        """按本轮宿主选项提交提问，等待运行与持久化结束后返回结果。"""
        with self._operation():
            options = options or RunOptions()
            self._cancel_event = options.cancel_event
            turn = await self._begin_turn(prompt)
            try:
                outcome = await self._run_turn(turn, options)
            except asyncio.CancelledError as exc:
                # 外层任务的取消向上传播前，保留已经产生副作用的消息。
                await self._finish_turn(turn, turn.interrupted(exc))
                raise
            return await self._finish_turn(turn, outcome)

    async def _begin_turn(self, prompt: str) -> _Turn:
        """按提问激活会话，元数据保存成功后才返回本轮提交。"""
        session = self.current or Session(workspace=str(self.store.workspace))
        previous_title = session.title
        session.begin(prompt)
        try:
            await asyncio.to_thread(self.store.write_meta, session)
        except (Exception, asyncio.CancelledError):
            session.title = previous_title
            session.status = "waiting_for_input"
            raise
        self.current = session
        return _Turn(session, prompt)

    async def _run_turn(self, turn: _Turn, options: RunOptions) -> RunOutcome:
        """恢复本轮历史并按宿主选项执行，读取失败时直接返回失败结果。"""
        if not options.cancel_event.is_set():
            try:
                turn.context = await asyncio.to_thread(self.store.read_context, turn.session)
            except Exception as exc:
                return turn.interrupted(exc)
            turn.history_length = len(turn.context.messages)

        return await self.runner.run(
            turn.prompt, turn.context, options, session_id=turn.session.id, on_start=turn.start,
        )

    async def _finish_turn(self, turn: _Turn, outcome: RunOutcome) -> RunOutcome:
        """按运行结果先保存本轮原始增量，再提交可用摘要，返回包含持久化提示的结果。"""
        saved = False
        try:
            if turn.run_id is not None:
                saved, outcome = await self._save_run(turn, outcome)
        finally:
            turn.session.finish()

        candidate = None
        if saved and outcome.status == "success" and turn.summary_changed():
            candidate = turn.context
        return await self._update_meta(turn.session, candidate, outcome)

    async def _save_run(self, turn: _Turn, outcome: RunOutcome) -> tuple[bool, RunOutcome]:
        """按本轮编号追加原始记录，返回保存标志和运行结果，失败不重试工具。"""
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": outcome.run_id})
        try:
            await asyncio.to_thread(self.store.append_run, turn.session.id, turn.record(outcome))
        except (OSError, SessionError):
            log.warning("session append failed status=%s", outcome.status)
            status = "cancelled" if outcome.status == "cancelled" else "failed"
            return False, RunOutcome(outcome.run_id, status, reason="会话保存失败，请先核对工作区，已完成的操作不会撤销")
        except Exception as exc:
            log_unexpected(log, exc)
            return False, RunOutcome(outcome.run_id, "failed", reason="保存会话时发生异常，请查看本地日志。")
        return True, outcome

    async def _update_meta(self, session: Session, candidate: Context | None, outcome: RunOutcome) -> RunOutcome:
        """更新会话及可选候选摘要，索引失败时保留运行结果并附加重新加载提示。"""
        try:
            await asyncio.to_thread(self.store.write_meta, session, candidate)
        except (OSError, SessionError):
            logging.getLogger("easycode").warning("session meta update failed", extra={"run_id": outcome.run_id})
            reason = (outcome.reason or "") + " 会话信息更新失败，请重新加载会话。"
            return replace(outcome, reason=reason.strip())
        return outcome
