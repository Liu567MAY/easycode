"""按工作区校验会话归属，每次运行只向历史追加一行。"""

import hashlib
import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import ValidationError

from agent_core.context import Context
from coding_agent.session.model import SESSION_ID_PATTERN, RunStatus, Session, SessionRun


log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": "-"})


class SessionError(Exception):
    """可以直接展示给用户的会话错误。"""


def _is_complete(messages: list[dict]) -> bool:
    """只接纳从用户提问到最终回答的完整一轮，工具结果必须紧跟调用并逐个配对。"""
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
        seen = set()
        for call in calls:
            if not isinstance(call, dict) or call.get("type", "function") != "function" or index >= len(messages):
                return False
            call_id = call.get("id")
            function = call.get("function")
            if not isinstance(call_id, str) or not call_id or call_id in seen:
                return False
            if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                return False
            if not isinstance(function.get("arguments"), str):
                return False
            seen.add(call_id)
            result = messages[index]
            if result.get("role") != "tool" or result.get("tool_call_id") != call_id:
                return False
            if not isinstance(result.get("content"), str):
                return False
            index += 1
    return False


def _summary_digest(summary: str, messages: list[dict], end: int) -> str:
    """返回摘要和已覆盖消息的校验值，防止跳过损坏记录后同一边界指向其他消息。"""
    digest = hashlib.sha256(summary.encode("utf-8"))
    for index in range(end):
        digest.update(json.dumps(messages[index], ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


class SessionStore:
    def __init__(self, workspace: Path, *, root: Path | None = None):
        self.workspace = workspace.resolve()
        self.root = (root or Path.home() / ".easycode" / "sessions").expanduser().resolve()

    def _path(self, session_id: str, name: str) -> Path:
        if not re.fullmatch(SESSION_ID_PATTERN, session_id):
            raise SessionError("会话编号无效")
        path = self.root / session_id / name
        # 会话目录和文件不能通过链接指向其他会话或工作区文件。
        if path.resolve() != path or (path.exists() and (not path.is_file() or path.stat().st_nlink > 1)):
            raise SessionError("会话路径不安全")
        return path

    def write_meta(self, session: Session, context: Context | None = None) -> None:
        """原子写入会话元数据，仅在原始记录已保存时传入上下文以更新摘要，无返回值。"""
        if Path(session.workspace) != self.workspace:
            raise SessionError("会话不属于当前工作区")
        path = self._path(session.id, "meta.json")
        if path.parent.exists():
            # 不能用内存中的旧会话覆盖已经换成其他工作区的元数据。
            self.read_meta(session.id)
        else:
            path.parent.mkdir(mode=0o700, parents=True)
        updates = {}
        if context is not None:
            end = context.compacted_until
            updates = {
                "summary": context.summary,
                "compacted_until": end,
                "summary_digest": _summary_digest(context.summary, context.messages, end) if end else "",
            }
        stream = NamedTemporaryFile(dir=path.parent, delete=False)
        temporary = Path(stream.name)
        try:
            with stream:
                stream.write(session.model_copy(update=updates).model_dump_json(indent=2).encode("utf-8"))
            temporary.replace(path)
            for name, value in updates.items():
                setattr(session, name, value)
        finally:
            temporary.unlink(missing_ok=True)

    def read_meta(self, session_id: str) -> Session:
        path = self._path(session_id, "meta.json")
        try:
            session = Session.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            raise SessionError("找不到会话") from None
        except ValidationError:
            raise SessionError("会话元数据损坏") from None
        if session.id != session_id or Path(session.workspace) != self.workspace:
            raise SessionError("会话不属于当前工作区")
        return session

    def list_sessions(self) -> list[Session]:
        sessions = []
        for directory in self.root.glob("sess-*"):
            try:
                sessions.append(self.read_meta(directory.name))
            except (SessionError, OSError):
                # 同一台机器上的其他项目、损坏或不可读取的会话都不出现在列表中。
                continue
        return sorted(sessions, key=lambda session: session.updated_at, reverse=True)

    def read_runs(self, session_id: str) -> Iterator[SessionRun]:
        self.read_meta(session_id)
        path = self._path(session_id, "thread.jsonl")
        if not path.exists():
            return
        with path.open("rb") as stream:
            for number, line in enumerate(stream, start=1):
                try:
                    yield SessionRun.model_validate_json(line)
                except ValidationError:
                    log.warning("session=%s invalid thread line=%d", session_id, number)

    def read_messages(self, session_id: str) -> list[dict]:
        messages = []
        for run in self.read_runs(session_id):
            if run.status != "success":
                continue
            if not _is_complete(run.messages):
                log.warning("session=%s incomplete run skipped", session_id)
                continue
            messages.extend(run.messages)
        return messages

    def read_context(self, session: Session) -> Context:
        """用会话的可回放历史构建上下文，摘要过期或边界拆开工具批次时返回原始历史。"""
        messages = self.read_messages(session.id)
        end = session.compacted_until
        if (
            session.summary.strip() and 0 < end < len(messages)
            and messages[end]["role"] != "tool"
            and session.summary_digest == _summary_digest(session.summary, messages, end)
        ):
            return Context(messages=messages, summary=session.summary, compacted_until=end)
        return Context(messages=messages)

    def append_messages(self, session_id: str, run_id: str, status: RunStatus, messages: list[dict]) -> None:
        self.read_meta(session_id)
        path = self._path(session_id, "thread.jsonl")
        run = SessionRun(run_id=run_id, status=status, messages=messages)
        data = run.model_dump_json().encode("utf-8") + b"\n"
        with path.open("a+b") as stream:
            # 仅在末尾缺少换行时核对最后一行，保留完整记录，丢弃未写完的 JSON 片段。
            if stream.tell():
                stream.seek(-1, 2)
                if stream.read(1) != b"\n":
                    stream.seek(0)
                    for line in stream:
                        tail = line
                    try:
                        json.loads(tail)
                    except (ValueError, RecursionError):
                        stream.truncate(stream.tell() - len(tail))
                    else:
                        data = b"\n" + data
            stream.write(data)
