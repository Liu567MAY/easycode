"""管理单次任务的消息历史，决定何时执行工具、继续请求或结束。"""

import logging
from collections.abc import Callable, Coroutine
from threading import Event
from time import perf_counter

from agent_core import trace_span
from agent_core.cancellation import check_cancelled
from agent_core.tools.invocation import invoke_tool
from agent_core.tools.registry import ToolRegistry


class RunError(Exception):
    """可向用户展示的运行失败原因。"""


# 模型接收消息列表和工具定义，返回一条助手消息。
Model = Callable[[list[dict], list[dict]], Coroutine[None, None, dict]]


async def agent_loop(
    prompt: str,
    model: Model,
    registry: ToolRegistry,
    run_id: str,
    max_rounds: int = 40,
    *,
    system_prompt: str | None = None,
    cancel_event: Event | None = None,
    messages: list[dict] | None = None,
) -> str:
    """在调用方提供的历史后追加本轮消息，便于中途停止时保留已经完成的操作。"""
    log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
    if messages is None:
        messages = []
    # 系统提示词只属于本次请求，不能随会话历史重复保存。
    system = [{"role": "system", "content": system_prompt}] if system_prompt else []
    messages.append({"role": "user", "content": prompt})
    tools = registry.tool_schemas()
    # 最后一轮工具执行后，仍允许模型读到结果并给出最终回答。
    for turn in range(max_rounds + 1):
        check_cancelled(cancel_event)
        start = perf_counter()
        log.info("model request=%d messages=%d", turn + 1, len(system) + len(messages))
        with trace_span("llm"):
            response = await model(system + messages, tools)
            check_cancelled(cancel_event)
            messages.append(response)
            tool_calls = response.get("tool_calls") or []
            log.info("model response calls=%d elapsed=%.3fs", len(tool_calls), perf_counter() - start)
            if not tool_calls:
                if not response.get("content"):
                    raise RunError("模型没有返回可用回答")
                return response["content"]
        if turn == max_rounds:
            break
        for tool_call in tool_calls:
            check_cancelled(cancel_event)
            tool_result = await invoke_tool(tool_call, registry, log)
            messages.append(tool_result)
            # 文件可能在收到取消信号前已经写入，必须先留下这次操作的真实结果。
            check_cancelled(cancel_event)
    raise RunError(f"已达到工具轮数上限（{max_rounds}）")
