"""登记本轮压缩请求，执行时机由通用循环决定。"""

from agent_core.compactor import Compactor
from agent_core.tools.base import BaseTool
from coding_agent.workspace import ToolArgs


class CompactTool(BaseTool[ToolArgs]):
    name = "compact"
    description = "对话较长时请求总结早期历史，保留近期消息。本批工具执行结束后处理，无需参数。"
    params_model = ToolArgs

    def __init__(self, compactor: Compactor) -> None:
        """绑定本次运行的压缩器，无返回值。"""
        self.compactor = compactor

    async def invoke(self, params: ToolArgs) -> str:
        """接收已校验的空参数，返回登记回执，避免在工具结果尚未配对时发起摘要请求。"""
        self.compactor.request_compaction()
        return "已登记压缩请求，本批工具完成后将尝试总结早期历史。"
