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

from agent_core import Model, RunError
from agent_core.cancellation import check_cancelled
from agent_core.compactor import Compactor
from agent_core.context import Context
from agent_core.loop import agent_loop
from agent_core.tools.base import ToolError
from agent_core.tools.registry import ToolRegistry
from coding_agent import RunStatus
from coding_agent.run_log import log_unexpected
from coding_agent.tools.approval import Approval
from coding_agent.tools.base import ToolNotice
from coding_agent.tools.builtin import (
    CompactTool, EditFileTool, FindFilesTool, ListDirTool, ReadFileTool, RunTestsTool, SearchTextTool, WriteFileTool,
)
from coding_agent.tracing import finish_trace, start_trace
from coding_agent.workspace import MAX_OUTPUT, decode_text, read_bytes, resolve_path
from llm.deepseek import CONTEXT_WINDOW, OUTPUT_RESERVE, complete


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

    @property
    def workspace(self) -> Path:
        return self._workspace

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

    def _build_system_prompt(self) -> str:
        """每次提交读取一次工作区根目录的项目约定，同轮工具调用期间保持不变。"""
        if not self._workspace.is_dir():
            raise RunError("工作区目录不存在")
        base = SYSTEM_PROMPT.format(workspace=self._workspace)
        try:
            # resolve_path 会把文件缺失也转成 ToolError。先用 lstat 区分缺失，再由它复查链接等路径限制。
            (self._workspace / "AGENTS.md").lstat()
            target = resolve_path(self._workspace, "AGENTS.md")
            data, truncated = read_bytes(target)
            rules = decode_text(data, truncated).strip()
        except FileNotFoundError:
            return base
        except (ToolError, OSError):
            raise RunError("无法读取工作区的 AGENTS.md") from None
        if not rules and not truncated:
            return base
        if truncated or len(rules) > MAX_OUTPUT:
            marker = "\n[AGENTS.md 已截断]"
            rules = rules[:MAX_OUTPUT - len(marker)] + marker
        return f"{base}\n## 项目约定（AGENTS.md）\n{rules}"

    def _build_registry(
        self, compactor: Compactor, *, on_tool: ToolNotice | None = None, approve: Approval | None = None,
        direct_write: bool = False, cancel_event: Event | None = None,
    ) -> ToolRegistry:
        """按本轮权限、通知、审批及取消信号创建注册表，压缩工具与 Loop 共用传入的压缩器。"""
        registry = ToolRegistry()
        for tool_class in (ReadFileTool, ListDirTool, FindFilesTool, SearchTextTool):
            registry.register(tool_class(self._workspace, on_tool, cancel_event=cancel_event))
        registry.register(CompactTool(compactor))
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
        context: Context | None = None,
        session_id: str | None = None,
    ) -> RunOutcome:
        """按宿主的权限、回调和取消信号执行提问，返回运行结果。

        提供上下文时原地追加消息并更新摘要，省略时使用独立上下文。会话编号仅用于追踪。
        """
        run_id = uuid4().hex
        trace = start_trace(run_id, session_id)
        if self._cancel_event is not None:
            finish_trace(trace, "failed", "RunnerBusy")
            return RunOutcome(run_id, "failed", reason="已有任务正在运行")
        cancel_event = cancel_event or Event()
        self._cancel_event = cancel_event
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
        start = perf_counter()
        outer_cancel = None
        error_type = None
        log.info("run started")
        try:
            if on_start is not None:
                on_start(run_id)
            check_cancelled(cancel_event)
            if context is None:
                context = Context()
            context.system_prompt = await asyncio.to_thread(self._build_system_prompt)
            check_cancelled(cancel_event)
            compactor = Compactor(CONTEXT_WINDOW - OUTPUT_RESERVE)
            registry = self._build_registry(
                compactor, on_tool=on_tool, approve=approve, direct_write=direct_write, cancel_event=cancel_event,
            )
            answer = await agent_loop(
                prompt, self._request_model, registry, run_id, context=context,
                compactor=compactor, cancel_event=cancel_event,
            )
        except (asyncio.CancelledError, CancelledError, RunError) as exc:
            error_type = type(exc).__name__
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
            error_type = type(exc).__name__
            log_unexpected(log, exc)
            outcome = RunOutcome(run_id, "failed", reason="程序异常，请查看本地日志。")
        else:
            outcome = RunOutcome(run_id, "success", result=answer)
        finally:
            self._cancel_event = None
        finish_trace(trace, outcome.status, error_type)
        log.info("run finished status=%s elapsed=%.3fs", outcome.status, perf_counter() - start)
        if outer_cancel is not None:
            raise outer_cancel
        return outcome
