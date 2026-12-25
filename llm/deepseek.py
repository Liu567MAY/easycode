"""调用深度求索模型服务，将响应转换为运行内核使用的消息。"""

import os
from contextvars import ContextVar

from openai import APIError, APIStatusError, APITimeoutError, AsyncOpenAI, omit

from agent_core import RunError


MODEL_NAME = "deepseek-flash"
CONTEXT_WINDOW = 1_000_000
OUTPUT_RESERVE = 32_000
# 模型请求运行在独立 Task，使用当前请求专属的字典传回计数，避免污染会话消息。
token_usage: ContextVar[dict[str, int] | None] = ContextVar("token_usage", default=None)


async def complete(messages: list[dict], tools: list[dict]) -> dict:
    """发送消息和工具定义，返回保留调用编号的助手消息。摘要请求传空工具列表。"""
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise RunError("缺少环境变量 DEEPSEEK_API_KEY")
    try:
        async with AsyncOpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=45, max_retries=0) as client:
            result = await client.chat.completions.create(
                model=MODEL_NAME, messages=messages, tools=tools or omit, extra_body={"thinking": {"type": "disabled"}}
            )
    except APITimeoutError:
        raise RunError("模型请求超时") from None
    except APIStatusError as exc:
        raise RunError(f"模型请求失败，HTTP {exc.status_code}") from None
    except APIError:
        raise RunError("模型请求失败，请检查网络或服务状态") from None

    counts = token_usage.get()
    if counts is not None and (usage := getattr(result, "usage", None)) is not None:
        for name, field in (
            ("input_tokens", "prompt_tokens"),
            ("output_tokens", "completion_tokens"),
            ("total_tokens", "total_tokens"),
        ):
            value = getattr(usage, field, None)
            if type(value) is int and value >= 0:
                counts[name] = value
    choice = result.choices[0]
    if choice.finish_reason not in ("stop", "tool_calls"):
        raise RunError("模型响应未正常完成")
    return choice.message.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True)
