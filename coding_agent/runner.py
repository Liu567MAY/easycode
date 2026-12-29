"""组装一次编程任务，统一记录运行状态并返回结果。"""

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import dataclass, field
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
class RunOptions:
    """本轮由宿主锁定的权限与回调，每次提交独立创建取消信号。"""

    on_tool: ToolNotice | None = None
    approve: Approval | None = None
    direct_write: bool = False
    cancel_event: Event = field(default_factory=Event)


@dataclass(frozen=True)
class RunOutcome:
    """一次运行的最终结果，失败原因可直接展示给用户。"""
    run_id: str
    status: RunStatus
    result: str = ""
    reason: str | None = None
    compact_requests: int = 0


class AgentRunner:
    """复用工作区和模型，每次运行独立组装工具与审批权限。"""

    input_budget = CONTEXT_WINDOW - OUTPUT_RESERVE

    def __init__(self, workspace: Path, model: Model = complete) -> None:
        """绑定工作区和异步模型，无返回值。"""
        self._workspace = workspace.resolve()
        self._model = model
        self._cancel_event: Event | None = None
        self._request: asyncio.Task[dict] | None = None

    @property
    def workspace(self) -> Path:
        """无参数，返回已固定的工作区绝对路径。"""
        return self._workspace

    def cancel(self) -> None:
        """无参数，通知工具停止并取消当前模型请求，由运行协程等待收尾，无返回值。"""
        if self._cancel_event is None or self._cancel_event.is_set():
            return
        self._cancel_event.set()
        if self._request is not None:
            self._request.cancel()

    async def _request_model(self, messages: list[dict], tools: list[dict]) -> dict:
        """按消息与工具定义发起可取消的主请求或摘要请求，返回模型响应。"""
        self._request = asyncio.create_task(self._model(messages, tools))
        try:
            return await self._request
        finally:
            self._request = None

    def _build_system_prompt(self) -> str:
        """无参数，每次提交读取一次工作区根目录的约定，返回本轮共用的系统提示词。"""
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

    def _build_registry(self, compactor: Compactor, options: RunOptions) -> ToolRegistry:
        """按本轮权限创建工具注册表，压缩工具与主循环共用传入的压缩器。"""
        registry = ToolRegistry()
        for tool_class in (ReadFileTool, ListDirTool, FindFilesTool, SearchTextTool):
            registry.register(tool_class(self.workspace, options.on_tool, cancel_event=options.cancel_event))
        registry.register(CompactTool(compactor))

        if options.direct_write or options.approve is not None:
            for tool_class in (EditFileTool, WriteFileTool):
                registry.register(tool_class(
                    self.workspace, options.on_tool, approve=options.approve,
                    direct_write=options.direct_write, cancel_event=options.cancel_event,
                ))
        if options.approve is not None:
            registry.register(RunTestsTool(
                self.workspace, options.on_tool, approve=options.approve, cancel_event=options.cancel_event,
            ))
        return registry

    def _failure(
        self, run_id: str, exc: Exception | asyncio.CancelledError, log: logging.LoggerAdapter,
    ) -> RunOutcome:
        """将指定运行的异常转换为可展示结果，只在这里记录预期错误或脱敏堆栈。"""
        if isinstance(exc, (asyncio.CancelledError, CancelledError)):
            return RunOutcome(run_id, "cancelled", reason="任务已取消")
        if isinstance(exc, RunError):
            if self._cancel_event is not None and self._cancel_event.is_set():
                return RunOutcome(run_id, "cancelled", reason="任务已取消")
            log.warning("run failed reason=%s", exc)
            return RunOutcome(run_id, "failed", reason=str(exc))
        log_unexpected(log, exc)
        return RunOutcome(run_id, "failed", reason="程序异常，请查看本地日志。")

    async def run(
        self,
        prompt: str,
        context: Context | None = None,
        options: RunOptions | None = None,
        *,
        session_id: str | None = None,
        on_start: Callable[[str], None] | None = None,
    ) -> RunOutcome:
        """执行提问，按宿主选项更新可选的上下文，返回本轮结果。

        会话编号只用于追踪。接纳任务后才用 on_start 通知调用方记录运行编号。
        """
        run_id = uuid4().hex
        trace = start_trace(run_id, session_id)
        if self._cancel_event is not None:
            finish_trace(trace, "failed", "RunnerBusy")
            return RunOutcome(run_id, "failed", reason="已有任务正在运行")

        context = context or Context()
        options = options or RunOptions()
        self._cancel_event = options.cancel_event
        log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
        start = perf_counter()
        outcome: RunOutcome | None = None
        error_type = None
        log.info("run started")
        try:
            if on_start is not None:
                on_start(run_id)

            check_cancelled(options.cancel_event)
            context.system_prompt = await asyncio.to_thread(self._build_system_prompt)
            check_cancelled(options.cancel_event)

            compactor = Compactor(self.input_budget)
            registry = self._build_registry(compactor, options)
            answer = await agent_loop(
                prompt, self._request_model, registry, run_id,
                context=context, compactor=compactor, cancel_event=options.cancel_event,
            )
            outcome = RunOutcome(run_id, "success", answer, compact_requests=compactor.request_count)
        except (Exception, asyncio.CancelledError) as exc:
            error_type = type(exc).__name__
            outcome = self._failure(run_id, exc, log)
            # 宿主直接取消外层任务时，先结束追踪，再由会话层落盘并继续传播。
            if isinstance(exc, asyncio.CancelledError) and not options.cancel_event.is_set():
                options.cancel_event.set()
                raise
        finally:
            self._cancel_event = None
            status = outcome.status if outcome else "failed"
            finish_trace(trace, status, error_type)
            log.info("run finished status=%s elapsed=%.3fs", status, perf_counter() - start)
        return outcome
