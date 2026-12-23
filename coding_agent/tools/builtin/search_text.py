"""搜索文本文件，返回匹配行及其相对路径和行号。"""

import asyncio
from collections.abc import Iterator

from pydantic import Field

from agent_core.tools.base import ToolError
from coding_agent.tools.base import WorkspaceTool
from coding_agent.tools.scan import Scan
from coding_agent.workspace import MAX_FILE_BYTES, ToolArgs, decode_text, read_bytes, resolve_path


MAX_SEARCH_BYTES = 8 * MAX_FILE_BYTES


class SearchTextArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=512, description="区分大小写的字面文本")
    path: str = Field(default=".", min_length=1, max_length=1024, description="相对目录或文件，默认整个工作区")


class SearchTextTool(WorkspaceTool[SearchTextArgs]):
    name = "search_text"
    description = "在 UTF-8 文件中搜索字面文本，返回相对路径、行号和匹配行。"
    params_model = SearchTextArgs

    async def execute(self, params: SearchTextArgs) -> str:
        return await asyncio.to_thread(self._search, params)

    def _search(self, params: SearchTextArgs) -> str:
        root = self.workspace
        start = resolve_path(root, params.path)
        scan = Scan(root)

        def matches() -> Iterator[dict]:
            remaining = MAX_SEARCH_BYTES
            files = [start] if start.is_file() else scan.paths(start, recursive=True)
            for target in files:
                if remaining <= 0:
                    scan.truncated = True
                    break
                limit = min(remaining, MAX_FILE_BYTES)
                data, truncated = read_bytes(target, limit)
                remaining -= len(data) + int(truncated)
                if truncated:
                    scan.truncated = True
                    continue
                try:
                    text = decode_text(data)
                except ToolError:
                    continue
                for number, line in enumerate(text.splitlines(), 1):
                    if params.query in line:
                        yield {"path": target.relative_to(root).as_posix(), "line": number, "text": line}

        return scan.collect("matches", matches())
