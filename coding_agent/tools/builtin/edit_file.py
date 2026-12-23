"""对唯一匹配的文本生成预览，在落盘前再次检查文件。"""

import asyncio
import os
from collections.abc import Callable

from pydantic import Field

from agent_core.cancellation import check_cancelled
from agent_core.tools.base import ToolError
from coding_agent.tools.approval import confirm, preview_diff
from coding_agent.tools.base import WorkspaceTool
from coding_agent.workspace import MAX_FILE_BYTES, MAX_OUTPUT, FileArgs, decode_text, read_bytes, resolve_path


class EditFileArgs(FileArgs):
    old_text: str = Field(min_length=1, max_length=MAX_OUTPUT, description="必须唯一匹配的原文，包含原始空白和换行")
    new_text: str = Field(max_length=MAX_OUTPUT, description="替换后的文本，可为空")


class EditFileTool(WorkspaceTool[EditFileArgs]):
    name = "edit_file"
    description = "替换工作区已有文件中唯一匹配的原文。"
    params_model = EditFileArgs

    async def execute(self, params: EditFileArgs) -> str:
        preview, commit = await asyncio.to_thread(self._prepare, params)
        if not self.direct_write:
            await confirm(self.approve, preview, self.cancel_event)
        await asyncio.to_thread(commit)
        return "已替换一处文本"

    def _prepare(self, params: EditFileArgs) -> tuple[str, Callable[[], None]]:
        root, path = self.workspace, params.path
        old_text, new_text = params.old_text, params.new_text
        target = resolve_path(root, path)
        original, truncated = read_bytes(target)
        if truncated:
            raise ToolError("文件超出读取上限，不能用截断内容编辑")
        before = decode_text(original)
        index = before.find(old_text)
        if index < 0 or before.find(old_text, index + 1) >= 0:
            raise ToolError("原文必须且只能匹配一次")
        if old_text == new_text or "\x00" in new_text:
            raise ToolError("替换文本无效或没有变化")
        after = before.replace(old_text, new_text, 1)
        updated = after.encode("utf-8")
        if len(updated) > MAX_FILE_BYTES:
            raise ToolError("修改后文件过大")
        snapshot = target.stat()

        def commit() -> None:
            # 不用 w 模式，先对将要写入的同一个文件句柄核对身份和原始字节。
            if resolve_path(root, path) != target:
                raise ToolError("写入前路径已变化")
            with target.open("r+b") as stream:
                current = os.fstat(stream.fileno())
                if (not os.path.samestat(snapshot, current) or snapshot.st_mtime_ns != current.st_mtime_ns
                        or stream.read(MAX_FILE_BYTES + 1) != original):
                    raise ToolError("写入前文件已变化，请重新读取")
                check_cancelled(self.cancel_event)
                stream.seek(0)
                stream.write(updated)
                stream.truncate()

        preview = "" if self.direct_write else preview_diff(root, target, before, after)
        return preview, commit
