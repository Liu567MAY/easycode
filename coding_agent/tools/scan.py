"""目录列表、文件查找和文本搜索共用的遍历与结果上限。"""

import json
import os
from collections.abc import Iterator
from pathlib import Path

from agent_core.tools.base import ToolError
from coding_agent.workspace import MAX_OUTPUT, protected, resolve_path


MAX_ENTRIES = 2_000
MAX_DEPTH = 32
MAX_RESULTS = 100


class Scan:
    """一次调用共享扫描和返回预算，跳过的目录项也占扫描额度。"""

    def __init__(self, root: Path):
        self.root = root
        self.truncated = False

    def paths(self, start: Path, *, recursive: bool) -> Iterator[Path]:
        pending = [(start, 0)]
        remaining = MAX_ENTRIES
        while pending:
            folder, depth = pending.pop()
            folder = resolve_path(self.root, folder.relative_to(self.root).as_posix())
            with os.scandir(folder) as entries:
                for entry in entries:
                    if remaining == 0:
                        self.truncated = True
                        return
                    remaining -= 1
                    if protected(entry.name):
                        continue
                    try:
                        target = resolve_path(self.root, str(Path(entry.path).relative_to(self.root)))
                    except ToolError:
                        continue
                    if recursive and target.is_dir():
                        if depth < MAX_DEPTH:
                            pending.append((target, depth + 1))
                        else:
                            self.truncated = True
                    else:
                        yield target

    def collect(self, key: str, items: Iterator) -> str:
        """按序列化后的长度计费，不能在半条 JSON 中间截断。"""
        rows = []
        remaining = MAX_OUTPUT - 64
        for item in items:
            row = json.dumps(item, ensure_ascii=False)
            if len(rows) >= MAX_RESULTS or len(row) > remaining:
                self.truncated = True
                break
            rows.append(row)
            remaining -= len(row) + 1
        return f'{{"{key}":[{",".join(rows)}],"truncated":{json.dumps(self.truncated)}}}'
