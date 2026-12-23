"""调用深度求索模型服务，将响应转换为运行内核使用的消息。"""

import os

from openai import APIError, APIStatusError, APITimeoutError, AsyncOpenAI

from agent_core.loop import RunError


async def complete(messages: list[dict], tools: list[dict]) -> dict:
    """发送一次非流式模型请求，保留回复正文、工具调用及其编号。"""
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise RunError("缺少环境变量 DEEPSEEK_API_KEY")
    try:
        async with AsyncOpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=45, max_retries=0) as client:
            result = await client.chat.completions.create(
                model="deepseek-flash", messages=messages, tools=tools, extra_body={"thinking": {"type": "disabled"}}
            )
    except APITimeoutError:
        raise RunError("模型请求超时") from None
    except APIStatusError as exc:
        raise RunError(f"模型请求失败，HTTP {exc.status_code}") from None
    except APIError:
        raise RunError("模型请求失败，请检查网络或服务状态") from None

    choice = result.choices[0]
    if choice.finish_reason not in ("stop", "tool_calls"):
        raise RunError("模型响应未正常完成")
    return choice.message.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True)
