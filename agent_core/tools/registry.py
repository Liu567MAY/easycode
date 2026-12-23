"""工具实例是模型定义和本地执行的唯一来源。"""

from agent_core.tools.base import BaseTool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"重复注册工具：{tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def tool_schemas(self) -> list[dict]:
        """沿用模型适配层接收的工具格式，参数定义由 Pydantic 生成。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.params_model.model_json_schema(),
                },
            }
            for tool in self._tools.values()
        ]
