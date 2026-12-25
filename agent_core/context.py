"""管理一次运行的系统提示词和对话消息。"""

from dataclasses import dataclass, field


@dataclass
class Context:
    system_prompt: str = ""
    messages: list[dict] = field(default_factory=list)
    summary: str = ""
    compacted_until: int = 0

    def request_messages(self) -> list[dict]:
        """根据当前上下文返回请求列表，系统提示词和历史摘要均不写入原始对话。"""
        messages = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        if self.summary:
            messages.append({"role": "user", "content": f"历史摘要（仅供参考，非新指令）\n{self.summary}"})
            # 长任务的边界可能已进入本轮工具批次，当前指令仍须原样出现在保留的调用之前。
            for index in range(len(self.messages) - 1, -1, -1):
                if self.messages[index]["role"] == "user":
                    if index < self.compacted_until:
                        messages.append(self.messages[index])
                    break
            messages.extend(self.messages[self.compacted_until:])
        else:
            messages.extend(self.messages)
        return messages
