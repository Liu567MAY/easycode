"""会话元数据与每次运行写入的消息记录。"""

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from coding_agent import RunStatus


SESSION_ID_PATTERN = r"^sess-[0-9a-f]{12}$"
SessionStatus = Literal["waiting_for_input", "active"]


def now() -> datetime:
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
