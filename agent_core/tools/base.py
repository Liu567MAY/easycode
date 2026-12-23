"""通用工具只声明参数模型和异步执行接口。"""

from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from pydantic import BaseModel


Params = TypeVar("Params", bound=BaseModel)


class ToolError(Exception):
    """可回填给模型的工具错误。"""


class BaseTool(ABC, Generic[Params]):
    name: str
    description: str
    params_model: type[Params]

    @abstractmethod
    async def invoke(self, params: Params) -> str:
        """执行已通过参数校验的调用，返回提供给模型的文本。"""
