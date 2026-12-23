"""组装一次编程任务，统一记录运行状态并返回结果。"""

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import perf_counter
from uuid import uuid4

from agent_core.cancellation import check_cancelled
from agent_core.loop import Model, RunError, agent_loop
from agent_core.tools.registry import ToolRegistry
from coding_agent.run_log import log_unexpected
from coding_agent.session.model import RunStatus, Session
from coding_agent.session.store import SessionError, SessionStore
from coding_agent.tools.approval import Approval
from coding_agent.tools.base import ToolNotice
from coding_agent.tools.builtin import (
    EditFileTool, FindFilesTool, ListDirTool, ReadFileTool, RunTestsTool, SearchTextTool, WriteFileTool,
)
from llm.deepseek import complete


SYSTEM_PROMPT = """你是 EasyCode，协助用户在当前工作区完成开发任务。
当前工作区：{workspace}
用户问工作区在哪时，直接返回上面的路径，不调用工具。
需要了解项目时，用可用工具核实；传给文件工具的路径以工作区为基准。任务完成后简要总结。
"""


@dataclass(frozen=True)
class RunOutcome:
    """一次运行的最终结果，失败原因可直接展示给用户。"""
    run_id: str
    status: RunStatus
    result: str = ""
    reason: str | None = None


class AgentRunner:
    """复用工作区和模型，每次运行独立组装工具与审批权限。"""

    def __init__(self, workspace: Path, model: Model = complete):
        self._workspace = workspace.resolve()
        self._model = model
        self._cancel_event: Event | None = None
        self._request: asyncio.Task[dict] | None = None

    def cancel(self) -> None:
        """在宿主事件循环中取消模型请求，通知工具停止并等待收尾。"""
        if self._cancel_event is None or self._cancel_event.is_set():
            return
        self._cancel_event.set()
        if self._request is not None:
            self._request.cancel()

    async def _request_model(self, messages: list[dict], tools: list[dict]) -> dict:
        self._request = asyncio.create_task(self._model(messages, tools))
        try:
            return await self._request
        finally:
            self._request = None

    def _build_registry(
        self, *, on_tool: ToolNotice | None = None, approve: Approval | None = None,
        direct_write: bool = False, cancel_event: Event | None = None,
    ) -> ToolRegistry:
        registry = ToolRegistry()
        for tool_class in (ReadFileTool, ListDirTool, FindFilesTool, SearchTextTool):
            registry.register(tool_class(self._workspace, on_tool, cancel_event=cancel_event))
        if direct_write or approve is not None:
            for tool_class in (EditFileTool, WriteFileTool):
                registry.register(tool_class(
                    self._workspace, on_tool, approve=approve, direct_write=direct_write, cancel_event=cancel_event
                ))
        if approve is not None:
            registry.register(RunTestsTool(self._workspace, on_tool, approve=approve, cancel_event=cancel_event))
        return registry

    async def run(
        self,
        prompt: str,
        *,
        on_start: Callable[[str], None] | None = None,
        on_tool: ToolNotice | None = None,
        approve: Approval | None = None,
        direct_write: bool = False,
        cancel_event: Event | None = None,
        session: Session | None = None,
        store: SessionStore | None = None,
    ) -> RunOutcome:
        """在宿主事件循环中运行一次任务，同一实例只接受一个活动任务。"""
        run_id = uuid4().hex
        if self._cancel_event is not None:
            return RunOutcome(run_id, "failed", reason="已有任务正在运行")
        cancel_event = cancel_event or Event()
        self._cancel_event = cancel_event
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
        start = perf_counter()
        session_id = None
        messages: list[dict] = []
        history_length = 0
        outer_cancel = None
        log.info("run started")
        try:
            if (session is None) != (store is None):
                raise RunError("会话和存储必须同时提供")
            if session is not None and store is not None:
                if Path(session.workspace) != self._workspace or store.workspace != self._workspace:
                    raise RunError("会话不属于当前工作区")
                session_id = session.id
            if on_start is not None:
                on_start(run_id)
            check_cancelled(cancel_event)
            if not await asyncio.to_thread(self._workspace.is_dir):
                raise RunError("工作区目录不存在")
            if session_id is not None and store is not None:
                try:
                    messages = await asyncio.to_thread(store.read_messages, session_id)
                except (OSError, SessionError):
                    raise RunError("无法读取会话历史") from None
                history_length = len(messages)
                check_cancelled(cancel_event)
            registry = self._build_registry(on_tool=on_tool, approve=approve, direct_write=direct_write, cancel_event=cancel_event)
            system_prompt = SYSTEM_PROMPT.format(workspace=self._workspace)
            answer = await agent_loop(
                prompt, self._request_model, registry, run_id,
                system_prompt=system_prompt, cancel_event=cancel_event, messages=messages,
            )
        except (asyncio.CancelledError, CancelledError, RunError) as exc:
            # 宿主退出时传播外层协程的取消，Ctrl+C 则正常返回任务结果。
            if isinstance(exc, asyncio.CancelledError) and not cancel_event.is_set():
                cancel_event.set()
                outer_cancel = exc
            if cancel_event.is_set() or isinstance(exc, CancelledError):
                outcome = RunOutcome(run_id, "cancelled", reason="任务已取消")
            else:
                log.warning("run failed reason=%s", exc)
                outcome = RunOutcome(run_id, "failed", reason=str(exc))
        except Exception as exc:
            log_unexpected(log, exc)
            outcome = RunOutcome(run_id, "failed", reason="程序异常，请查看本地日志。")
        else:
            outcome = RunOutcome(run_id, "success", result=answer)
        try:
            if session_id is not None and store is not None:
                # 即使取消发生在首次模型请求之前，也要保留收到的用户输入。
                added = messages[history_length:] or [{"role": "user", "content": prompt}]
                await asyncio.to_thread(store.append_messages, session_id, run_id, outcome.status, added)
        except (OSError, SessionError):
            log.warning("session append failed status=%s", outcome.status)
            status = "cancelled" if outcome.status == "cancelled" else "failed"
            outcome = RunOutcome(run_id, status, reason="会话保存失败，请先核对工作区，已完成的操作不会撤销")
        except Exception as exc:
            log_unexpected(log, exc)
            outcome = RunOutcome(run_id, "failed", reason="保存会话时发生异常，请查看本地日志。")
        finally:
            self._cancel_event = None
        log.info("run finished status=%s elapsed=%.3fs", outcome.status, perf_counter() - start)
        if outer_cancel is not None:
            raise outer_cancel
        return outcome
