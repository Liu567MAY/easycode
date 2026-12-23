"""读取工作区内的 UTF-8 文件，行号从 1 开始，两端都包含。"""

import asyncio

from pydantic import Field, model_validator

from coding_agent.tools.base import WorkspaceTool
from coding_agent.workspace import MAX_OUTPUT, FileArgs, decode_text, read_bytes, resolve_path


class ReadFileArgs(FileArgs):
    start_line: int = Field(default=1, ge=1, description="起始行，默认第一行")
    end_line: int | None = Field(default=None, ge=1, description="结束行，默认到文件末尾")

    @model_validator(mode="after")
    def check_range(self) -> "ReadFileArgs":
        if self.end_line is not None and self.end_line < self.start_line:
            raise ValueError("结束行不能早于起始行")
        return self


class ReadFileTool(WorkspaceTool[ReadFileArgs]):
    name = "read_file"
    description = "读取 UTF-8 文件，可按行指定范围。未标记已截断时为完整结果。"
    params_model = ReadFileArgs

    async def execute(self, params: ReadFileArgs) -> str:
        return await asyncio.to_thread(self._read, params)

    def _read(self, params: ReadFileArgs) -> str:
        """完整结果保持纯文本，只有超过返回上限才加截断标记。"""
        start_line, end_line = params.start_line, params.end_line
        target = resolve_path(self.workspace, params.path)
        data, truncated = read_bytes(target)
        content = decode_text(data, truncated)
        if start_line != 1 or end_line is not None:
            lines = content.splitlines(keepends=True)
            if end_line is not None and end_line < len(lines):
                truncated = False
            content = "".join(lines[start_line - 1:end_line])
        if len(content) > MAX_OUTPUT:
            marker = "\n[已截断，请按行范围继续读取]"
            return content[:MAX_OUTPUT - len(marker)] + marker
        if truncated:
            marker = "\n[已截断，达到单文件读取上限]"
            return content[:MAX_OUTPUT - len(marker)] + marker
        return content
