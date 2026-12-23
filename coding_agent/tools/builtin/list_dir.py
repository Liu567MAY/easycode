"""列出一层目录内容，区分文件和目录。"""

import asyncio

from pydantic import Field

from agent_core.tools.base import ToolError
from coding_agent.tools.base import WorkspaceTool
from coding_agent.tools.scan import Scan
from coding_agent.workspace import ToolArgs, resolve_path


class ListDirArgs(ToolArgs):
    path: str = Field(default=".", min_length=1, max_length=1024, description="相对目录，默认工作区根目录")


class ListDirTool(WorkspaceTool[ListDirArgs]):
    name = "list_dir"
    description = "列出相对目录的一层文件和子目录。"
    params_model = ListDirArgs

    async def execute(self, params: ListDirArgs) -> str:
        return await asyncio.to_thread(self._list_entries, params)

    def _list_entries(self, params: ListDirArgs) -> str:
        root = self.workspace
        start = resolve_path(root, params.path)
        if not start.is_dir():
            raise ToolError("不是目录")
        scan = Scan(root)
        entries = (
            {"path": item.relative_to(root).as_posix(), "type": "directory" if item.is_dir() else "file"}
            for item in scan.paths(start, recursive=False)
        )
        return scan.collect("entries", entries)
