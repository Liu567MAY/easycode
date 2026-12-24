"""只向 LangSmith 提交调用关系、时间、状态和计数，不采集业务输入输出。"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Iterator
from concurrent.futures import CancelledError
from contextlib import contextmanager
from contextvars import Token
from functools import lru_cache, partial
from typing import TYPE_CHECKING
from uuid import UUID

from agent_core import span_factory
from llm.deepseek import MODEL_NAME, token_usage

if TYPE_CHECKING:
    from langsmith import Client, RunTree


@lru_cache(maxsize=1)
def _client(key: str, endpoint: str | None) -> Client:
    # 未开启时不导入 SDK，也不启动它的后台发送线程。
    from langsmith import Client

    return Client(
        api_key=key, api_url=endpoint, auto_batch_tracing=True, timeout_ms=1500, tracing_mode="langsmith",
        hide_inputs=True, hide_outputs=True, omit_traced_runtime_info=True,
    )


def start_trace(run_id: str, session_id: str | None) -> tuple[RunTree | None, Token]:
    root = None
    key = os.getenv("LANGSMITH_API_KEY", "").strip()
    if key and os.getenv("LANGSMITH_TRACING", "").strip().lower() == "true":
        try:
            from langsmith import RunTree

            metadata = {"run_id": run_id}
            if session_id:
                metadata["session_id"] = session_id
            root = RunTree(
                id=UUID(run_id), name="AgentRunner.run", run_type="chain", inputs={},
                project_name=os.getenv("LANGSMITH_PROJECT") or "EasyCode",
                client=_client(key, os.getenv("LANGSMITH_ENDPOINT")), replicas=[], extra={"metadata": metadata},
            )
            root.post()
        except Exception:
            # SDK 异常可能携带请求信息，不能把异常正文或堆栈复制到日志。
            logging.getLogger("easycode").warning("trace start failed", extra={"run_id": run_id})
            root = None
    token = span_factory.set(partial(_span, root) if root is not None else None)
    return root, token


def _finish(run: RunTree, status: str, error: str | None, usage: dict[str, int] | None = None) -> None:
    try:
        if usage:
            run.set(usage_metadata=usage)
        run.end(error=error, metadata={"status": status})
        run.patch()
    except Exception:
        logging.getLogger("easycode").warning("trace finish failed", extra={"run_id": run.trace_id.hex})


@contextmanager
def _span(root: RunTree, kind: str, name: str) -> Iterator[None]:
    try:
        metadata: dict[str, str | int] = {"sequence": len(root.child_runs) + 1}
        if kind == "llm":
            metadata.update(ls_provider="deepseek", ls_model_name=MODEL_NAME)
        child = root.create_child(name or MODEL_NAME, run_type=kind, inputs={}, extra={"metadata": metadata})
        child.post()
    except Exception:
        logging.getLogger("easycode").warning("trace child failed", extra={"run_id": root.id.hex})
        child = None

    if child is None:
        # 离开 SDK 的异常处理块再运行模型或工具，避免把追踪异常串到业务异常上。
        yield
        return

    usage = {} if kind == "llm" else None
    token = token_usage.set(usage)
    try:
        yield
    except (asyncio.CancelledError, CancelledError):
        _finish(child, "cancelled", "CancelledError", usage)
        raise
    except Exception as exc:
        _finish(child, "failed", type(exc).__name__, usage)
        raise
    else:
        _finish(child, "success", None, usage)
    finally:
        token_usage.reset(token)


def finish_trace(trace: tuple[RunTree | None, Token], status: str, error: str | None = None) -> None:
    root, token = trace
    span_factory.reset(token)
    if root is not None:
        _finish(root, status, error)
