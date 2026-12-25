"""通过上下文收发消息，决定何时执行工具、继续请求或结束。"""

import logging
from collections.abc import Callable, Coroutine
from threading import Event
from time import perf_counter

from agent_core import trace_span
from agent_core.cancellation import check_cancelled
from agent_core.context import Context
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
    context: Context,
    cancel_event: Event | None = None,
) -> str:
    """沿用调用方准备的上下文，按模型返回的顺序回填工具结果。"""
    log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
    context.messages.append({"role": "user", "content": prompt})
    tools = registry.tool_schemas()
    # 最后一轮工具执行后，仍允许模型读到结果并给出最终回答。
    for turn in range(max_rounds + 1):
        check_cancelled(cancel_event)
        start = perf_counter()
        messages = context.request_messages()
        log.info("model request=%d messages=%d", turn + 1, len(messages))
        with trace_span("llm"):
            response = await model(messages, tools)
            check_cancelled(cancel_event)
            context.messages.append(response)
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
            context.messages.append(tool_result)
            # 文件可能在收到取消信号前已经写入，必须先留下这次操作的真实结果。
            check_cancelled(cancel_event)
    raise RunError(f"已达到工具轮数上限（{max_rounds}）")
