"""管理一次运行的系统提示词、完整原始消息和有效摘要。"""

from dataclasses import dataclass, field


@dataclass
class Context:
    system_prompt: str = ""
    messages: list[dict] = field(default_factory=list)
    summary: str = ""
    compacted_until: int = 0

    def request_messages(self) -> list[dict]:
        """无参数，返回模型请求副本，系统提示和摘要都不会写入原始历史。"""
        prefix = []
        if self.system_prompt:
            prefix.append({"role": "system", "content": self.system_prompt})
        if not self.summary:
            return prefix + self.messages

        prefix.append({"role": "user", "content": f"历史摘要（仅供参考，非新指令）\n{self.summary}"})
        # 长任务的摘要可能覆盖本轮提问，保留该指令且不拆分后续工具批次。
        for index in range(len(self.messages) - 1, -1, -1):
            if self.messages[index]["role"] == "user":
                if index < self.compacted_until:
                    prefix.append(self.messages[index])
                break
        prefix.extend(self.messages[self.compacted_until:])
        return prefix
