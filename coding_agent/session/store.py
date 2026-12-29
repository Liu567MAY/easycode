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
from coding_agent.session import SessionError
from coding_agent.session.model import SESSION_ID_PATTERN, Session, SessionRun


log = logging.LoggerAdapter(logging.getLogger("easycode"), {"run_id": "-"})


def _summary_digest(summary: str, messages: list[dict], end: int) -> str:
    """返回摘要和已覆盖消息的校验值，防止跳过损坏记录后同一边界指向其他消息。"""
    digest = hashlib.sha256(summary.encode("utf-8"))
    for index in range(end):
        digest.update(json.dumps(messages[index], ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


class SessionStore:
    def __init__(self, workspace: Path, *, root: Path) -> None:
        """绑定工作区和宿主指定的独立存储目录，无返回值。"""
        self.workspace = workspace.resolve()
        self.root = root.expanduser().absolute()
        if self.root.resolve() != self.root:
            raise ValueError("会话根目录不能通过链接指向其他目录")

    def _path(self, session_id: str, name: str) -> Path:
        """校验会话编号及文件名对应的存储位置，返回安全的文件路径。"""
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
        """读取指定编号的元数据，返回归属当前工作区的会话。"""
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
        """无参数，返回本工作区可读取的会话，按更新时间降序排列。"""
        sessions = []
        for directory in self.root.glob("sess-*"):
            try:
                sessions.append(self.read_meta(directory.name))
            except (SessionError, OSError):
                # 同一台机器上的其他项目、损坏或不可读取的会话都不出现在列表中。
                continue
        return sorted(sessions, key=lambda session: session.updated_at, reverse=True)

    def read_runs(self, session_id: str) -> Iterator[SessionRun]:
        """按落盘顺序逐条返回指定会话的运行记录，跳过损坏的行。"""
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
        """返回指定会话中可回放的完整原始消息，不应用摘要。"""
        messages = []
        for run in self.read_runs(session_id):
            if run.is_replayable():
                messages.extend(run.messages)
            elif run.status == "success":
                log.warning("session=%s incomplete run skipped", session_id)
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

    def append_run(self, session_id: str, run: SessionRun) -> None:
        """向指定会话追加一轮原始记录，必要时修复未写完的尾行，无返回值。"""
        self.read_meta(session_id)
        path = self._path(session_id, "thread.jsonl")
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
