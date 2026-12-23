"""会话元数据与每次运行写入的消息记录。"""

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field


SESSION_ID_PATTERN = r"^sess-[0-9a-f]{12}$"
SessionStatus = Literal["waiting_for_input", "active"]
RunStatus = Literal["success", "failed", "cancelled"]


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


class SessionRun(BaseModel):
    """消息保留模型和工具的原始协议字段，运行信息只放在外层。"""
    run_id: str = Field(min_length=1)
    status: RunStatus
    messages: list[dict]
