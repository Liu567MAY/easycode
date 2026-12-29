"""通过上下文收发消息，决定何时执行工具、继续请求或结束。"""

import logging
from threading import Event
from time import perf_counter

from agent_core import Model, RunError, trace_span
from agent_core.cancellation import check_cancelled
from agent_core.compactor import Compactor
from agent_core.context import Context
from agent_core.tools.invocation import invoke_tool
from agent_core.tools.registry import ToolRegistry


async def agent_loop(
    prompt: str,
    model: Model,
    registry: ToolRegistry,
    run_id: str,
    max_rounds: int = 40,
    *,
    context: Context,
    compactor: Compactor,
    cancel_event: Event | None = None,
) -> str:
    """将提问追加到上下文，按运行编号记录模型与注册表调用，返回最终回答。

    压缩器在每次主请求前处理历史，工具按批次顺序回填，受轮数上限和取消信号约束。
    """
    log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": run_id})
    context.messages.append({"role": "user", "content": prompt})
    tools = registry.tool_schemas()

    # 最后一轮工具执行后，仍允许模型读到结果并给出最终回答。
    for turn in range(max_rounds + 1):
        check_cancelled(cancel_event)
        # 只有上一批结果全部回填后才会进入下一轮，同批压缩请求只处理一次。
        messages = await compactor.prepare_request(context, tools, model, cancel_event, log)
        check_cancelled(cancel_event)

        start = perf_counter()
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
