"""管理一次运行的系统提示词和对话消息。"""

from dataclasses import dataclass, field


@dataclass
class Context:
    system_prompt: str = ""
    messages: list[dict] = field(default_factory=list)

    def request_messages(self) -> list[dict]:
        """原先由 Loop 在每次请求前拼接系统消息，现只在这里生成请求列表，避免系统消息落盘。"""
        if not self.system_prompt:
            return self.messages.copy()
        return [{"role": "system", "content": self.system_prompt}, *self.messages]
