"""编程助手应用层，负责组装运行时、模型、工作区工具和权限规则。"""

from typing import Literal


RunStatus = Literal["success", "failed", "cancelled"]
