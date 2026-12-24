"""解析模型传来的工具调用，校验参数并保留原调用编号。"""

import json
import logging
from time import perf_counter

from pydantic import ValidationError

from agent_core import trace_span
from agent_core.tools.base import Params, ToolError
from agent_core.tools.registry import ToolRegistry


def _validate_arguments(arguments: object, params_model: type[Params]) -> Params:
    """区分非法 JSON、非对象参数和合法的空对象。"""
    if not isinstance(arguments, str):
        raise ToolError("参数不是合法 JSON")
    try:
        data = json.loads(arguments)
    except (ValueError, RecursionError):
        raise ToolError("参数不是合法 JSON") from None
    if not isinstance(data, dict):
        raise ToolError("参数必须是 JSON 对象")
    try:
        return params_model.model_validate(data)
    except ValidationError:
        raise ToolError("参数不符合工具定义") from None


async def invoke_tool(tool_call: dict, registry: ToolRegistry, log: logging.LoggerAdapter) -> dict:
    """按名称查找工具，让成功结果和可预期的错误都带上原调用编号。"""
    start = perf_counter()
    function = tool_call.get("function")
    name = function.get("name") if isinstance(function, dict) else None
    tool = registry.get(name) if isinstance(name, str) else None
    # 只使用宿主注册的名字，未知工具名可能包含模型输出的敏感文本。
    name = tool.name if tool is not None else "unknown"
    try:
        with trace_span("tool", name):
            call_id = tool_call["id"]
            if tool is None:
                raise ToolError("未注册的工具")
            params = _validate_arguments(function.get("arguments"), tool.params_model)
            output = await tool.invoke(params)
    except ToolError as exc:
        output = f"工具错误：{exc}"
        log.warning("tool=%r tool_call_id=%r status=error elapsed=%.3fs", name, call_id, perf_counter() - start)
    else:
        log.info("tool=%r tool_call_id=%r status=ok elapsed=%.3fs", name, call_id, perf_counter() - start)
    return {"role": "tool", "tool_call_id": call_id, "content": output}
