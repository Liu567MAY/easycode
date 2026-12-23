"""生成待确认的完整修改预览，只有宿主能批准本次操作。"""

import difflib
from collections.abc import Awaitable, Callable
from pathlib import Path
from threading import Event

from agent_core.cancellation import check_cancelled
from agent_core.tools.base import ToolError
from coding_agent.workspace import MAX_OUTPUT


Approval = Callable[[str], Awaitable[bool]]


async def confirm(approve: Approval | None, preview: str, cancel_event: Event | None) -> None:
    """预览期间或批准后收到取消信号，均不能开始下一步。"""
    check_cancelled(cancel_event)
    allowed = await approve(preview) if approve is not None else False
    check_cancelled(cancel_event)
    if allowed is not True:
        raise ToolError("宿主未批准，未执行")


def preview_diff(root: Path, target: Path, before: str | None, after: str) -> str:
    """不截短待批准的修改，缺失的末尾换行也在预览中标出。"""
    name = target.relative_to(root).as_posix()
    source = "/dev/null" if before is None else f"a/{name}"
    lines = difflib.unified_diff(
        (before or "").splitlines(keepends=True), after.splitlines(keepends=True), source, f"b/{name}"
    )
    preview = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
    if not preview and before is None:
        preview = f"--- /dev/null\n+++ b/{name}\n（新建空文件）\n"
    if len(preview) > MAX_OUTPUT:
        raise ToolError("修改预览过长，请缩小修改范围")
    return f"工作区 {root}\n{preview}"
