"""把工作区、审批回调和界面通知绑定到本次任务。"""

from abc import abstractmethod
from collections.abc import Callable
from pathlib import Path
from threading import Event

from agent_core.cancellation import check_cancelled
from agent_core.tools.base import BaseTool, Params, ToolError
from coding_agent.tools.approval import Approval


ToolNotice = Callable[[str, str, bool], None]


class WorkspaceTool(BaseTool[Params]):
    def __init__(
        self, workspace: Path, on_tool: ToolNotice | None = None, *,
        approve: Approval | None = None, direct_write: bool = False, cancel_event: Event | None = None,
    ):
        self.workspace = workspace
        self.on_tool = on_tool
        self.approve = approve
        self.direct_write = direct_write
        self.cancel_event = cancel_event

    async def invoke(self, params: Params) -> str:
        """只通知界面工具状态和路径，正文和审批内容不进入通知。"""
        check_cancelled(self.cancel_event)
        try:
            output = await self.execute(params)
        except OSError as exc:
            message = "无法访问工作区或启动进程"
            if self.on_tool:
                self.on_tool(self.name, message, False)
            raise ToolError(message) from exc
        except ToolError as exc:
            if self.on_tool:
                self.on_tool(self.name, str(exc), False)
            raise
        if self.on_tool:
            detail = getattr(params, "path", getattr(params, "pattern", ""))
            self.on_tool(self.name, detail, True)
        return output

    @abstractmethod
    async def execute(self, params: Params) -> str:
        """子类在当前工作区内执行具体操作。"""
