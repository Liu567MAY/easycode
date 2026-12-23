"""在工作区独占创建文件，拒绝覆盖已有内容。"""

import asyncio
import os
from collections.abc import Callable

from pydantic import Field

from agent_core.cancellation import check_cancelled
from agent_core.tools.base import ToolError
from coding_agent.tools.approval import confirm, preview_diff
from coding_agent.tools.base import WorkspaceTool
from coding_agent.workspace import MAX_OUTPUT, FileArgs, resolve_path


class WriteFileArgs(FileArgs):
    content: str = Field(max_length=MAX_OUTPUT, description="新文件的完整 UTF-8 文本")


class WriteFileTool(WorkspaceTool[WriteFileArgs]):
    name = "write_file"
    description = "创建工作区新文件，不覆盖，不创建父目录。"
    params_model = WriteFileArgs

    async def execute(self, params: WriteFileArgs) -> str:
        preview, commit = await asyncio.to_thread(self._prepare, params)
        if not self.direct_write:
            await confirm(self.approve, preview, self.cancel_event)
        await asyncio.to_thread(commit)
        return "已创建文件"

    def _prepare(self, params: WriteFileArgs) -> tuple[str, Callable[[], None]]:
        root, path, content = self.workspace, params.path, params.content
        target = resolve_path(root, path, create=True)
        if "\x00" in content:
            raise ToolError("只能创建文本文件")
        parent = target.parent.stat()

        def commit() -> None:
            if resolve_path(root, path, create=True) != target or not os.path.samestat(parent, target.parent.stat()):
                raise ToolError("写入前目录已变化")
            # 独占创建保证最后一次检查之后出现的文件也不会被覆盖。
            check_cancelled(self.cancel_event)
            with target.open("xb") as stream:
                stream.write(content.encode("utf-8"))

        preview = "" if self.direct_write else preview_diff(root, target, None, content)
        return preview, commit
