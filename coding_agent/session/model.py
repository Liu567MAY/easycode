"""会话元数据与每次运行写入的消息记录。"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from coding_agent import RunStatus


SESSION_ID_PATTERN = r"^sess-[0-9a-f]{12}$"
SessionStatus = Literal["waiting_for_input", "active"]


def now() -> datetime:
    """无参数，返回当前 UTC 会话时间。"""
    return datetime.now(timezone.utc)


class Session(BaseModel):
    id: str = Field(default_factory=lambda: f"sess-{uuid4().hex[:12]}", pattern=SESSION_ID_PATTERN)
    title: str = ""
    workspace: str
    status: SessionStatus = "waiting_for_input"
    created_at: AwareDatetime = Field(default_factory=now)
    updated_at: AwareDatetime = Field(default_factory=now)
    run_ids: list[str] = Field(default_factory=list)
    summary: str = ""
    compacted_until: int = 0
    summary_digest: str = ""

    def begin(self, prompt: str) -> None:
        """按本次提问补全首个标题并标记运行中，无返回值。"""
        if not self.title:
            self.title = prompt[:40]
        self.status = "active"

    def finish(self) -> None:
        """无参数，结束本轮运行并更新时间，无返回值。"""
        self.status = "waiting_for_input"
        self.updated_at = now()

    @model_validator(mode="before")
    @classmethod
    def validate_summary(cls, data: object) -> object:
        """检查传入元数据的可选摘要字段，类型损坏时返回去掉摘要的会话数据。"""
        if isinstance(data, dict) and (
            not isinstance(data.get("summary", ""), str)
            or type(data.get("compacted_until", 0)) is not int
            or not isinstance(data.get("summary_digest", ""), str)
        ):
            return {**data, "summary": "", "compacted_until": 0, "summary_digest": ""}
        return data


class SessionRun(BaseModel):
    """消息保留模型和工具的原始协议字段，运行信息只放在外层。"""
    run_id: str = Field(min_length=1)
    status: RunStatus
    messages: list[dict]

    def is_replayable(self) -> bool:
        """无参数，判断本轮是否成功、工具结果逐个配对且存在最终回答。"""
        if self.status != "success":
            return False
        messages = self.messages
        if len(messages) < 2 or messages[0].get("role") != "user" or not isinstance(messages[0].get("content"), str):
            return False
        index = 1
        while index < len(messages):
            response = messages[index]
            index += 1
            if response.get("role") != "assistant":
                return False
            calls = response.get("tool_calls")
            if calls is None or calls == []:
                return index == len(messages) and isinstance(response.get("content"), str) and bool(response["content"])
            if not isinstance(calls, list) or not isinstance(response.get("content"), (str, type(None))):
                return False
            results = messages[index:index + len(calls)]
            if not self._paired(calls, results):
                return False
            index += len(calls)
        return False

    @staticmethod
    def _paired(calls: list[dict], results: list[dict]) -> bool:
        """检查一批工具调用的协议字段，返回结果是否按唯一编号逐项配对。"""
        if len(calls) != len(results):
            return False
        seen = set()
        for call, result in zip(calls, results):
            if not isinstance(call, dict) or call.get("type", "function") != "function":
                return False
            call_id = call.get("id")
            if not isinstance(call_id, str) or not call_id or call_id in seen:
                return False
            seen.add(call_id)
            function = call.get("function")
            if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                return False
            if not isinstance(function.get("arguments"), str):
                return False
            if result.get("role") != "tool" or result.get("tool_call_id") != call_id:
                return False
            if not isinstance(result.get("content"), str):
                return False
        return True


@dataclass(frozen=True)
class SessionSnapshot:
    """已校验的可回放问答与会话用量，不含工具正文和系统提示词。"""

    session: Session
    turns: list[tuple[str, str]]
    tokens: int
    compacted_until: int

    @property
    def skipped(self) -> int:
        """无参数，返回留在本地但未参与本次回放的轮数。"""
        return max(0, len(self.session.run_ids) - len(self.turns))

    @classmethod
    def from_history(cls, session: Session, messages: list[dict], tokens: int, covered: int) -> "SessionSnapshot":
        """按已校验的会话消息、估算用量和摘要边界返回快照，每轮只保留提问和最终回答。"""
        turns = []
        question = ""
        for message in messages:
            if message["role"] == "user":
                question = message["content"]
            elif message["role"] == "assistant" and not message.get("tool_calls"):
                turns.append((question, message["content"]))
        return cls(session, turns, tokens, covered)
