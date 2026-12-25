"""通用智能体运行内核，独立于具体模型和终端界面。"""

from collections.abc import Callable, Coroutine
from contextlib import AbstractContextManager, nullcontext
from contextvars import ContextVar
from typing import Literal


class RunError(Exception):
    """可向用户展示的运行失败原因。"""


# 主请求和摘要请求共用模型接口，传入消息和工具定义，返回一条助手消息。
Model = Callable[[list[dict], list[dict]], Coroutine[None, None, dict]]


# 宿主只观察调用边界，内核不接收追踪客户端，也不向它传递消息和工具参数。
SpanFactory = Callable[[str, str], AbstractContextManager]
span_factory: ContextVar[SpanFactory | None] = ContextVar("span_factory", default=None)


def trace_span(kind: Literal["llm", "tool"], name: str = "") -> AbstractContextManager:
    factory = span_factory.get()
    return factory(kind, name) if factory else nullcontext()
