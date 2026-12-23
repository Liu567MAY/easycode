"""根据相对路径匹配文件名，不打开文件。"""

import asyncio
from fnmatch import fnmatchcase
from functools import lru_cache

from pydantic import Field

from coding_agent.tools.base import WorkspaceTool
from coding_agent.tools.scan import Scan
from coding_agent.workspace import ToolArgs, check_relative


class FindFilesArgs(ToolArgs):
    pattern: str = Field(min_length=1, max_length=256, description="相对路径 glob，如 src/**/*.py 或 *.md")


def matches_glob(path: str, pattern: str) -> bool:
    """单个星号不跨目录，双星号也能匹配零层目录。"""
    if "/" not in pattern:
        return fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    parts = path.split("/")
    patterns = pattern.split("/")

    @lru_cache(None)
    def match(i: int, j: int) -> bool:
        if j == len(patterns):
            return i == len(parts)
        if patterns[j] == "**":
            return match(i, j + 1) or (i < len(parts) and match(i + 1, j))
        return i < len(parts) and fnmatchcase(parts[i], patterns[j]) and match(i + 1, j + 1)

    return match(0, 0)


class FindFilesTool(WorkspaceTool[FindFilesArgs]):
    name = "find_files"
    description = "按 glob 查找工作区文件，返回相对路径，不读正文。"
    params_model = FindFilesArgs

    async def execute(self, params: FindFilesArgs) -> str:
        return await asyncio.to_thread(self._find, params)

    def _find(self, params: FindFilesArgs) -> str:
        root = self.workspace
        check_relative(params.pattern)
        pattern = params.pattern.replace("\\", "/").removeprefix("./")
        scan = Scan(root)
        paths = (item.relative_to(root).as_posix() for item in scan.paths(root, recursive=True))
        return scan.collect("files", (path for path in paths if matches_glob(path, pattern)))
