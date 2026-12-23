"""只允许访问工作区内的普通文件和目录，统一处理扫描、读取与写入的边界。"""

import codecs
import stat
from pathlib import Path, PureWindowsPath

from pydantic import BaseModel, ConfigDict, Field

from agent_core.tools.base import ToolError


MAX_FILE_BYTES = 1024 * 1024
MAX_OUTPUT = 16_000
PRIVATE_NAMES = {
    ".git", ".venv", ".easycode", ".ssh", ".aws", ".gnupg", ".env", ".netrc", ".npmrc", ".pypirc",
    ".envrc", ".git-credentials", ".credentials", ".secrets", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa",
    "api_key", "api_keys", "apikey", "credentials", "secrets", "auth.json", "token.json",
}


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FileArgs(ToolArgs):
    path: str = Field(min_length=1, max_length=1024, description="工作区内的相对文件路径")


def protected(name: str) -> bool:
    name = name.casefold().rstrip(" .")
    return (
        name in PRIVATE_NAMES
        or name.startswith((".env.", "api_key.", "api_keys.", "apikey.", "credentials.", "secrets."))
        or name.endswith((".pem", ".key", ".p12", ".pfx", ".env", ".ppk"))
    )


def check_relative(path: str) -> None:
    """在解析之前拒绝绝对路径、设备名、网络路径和备用数据流。"""
    windows = PureWindowsPath(path)
    if not path.strip() or windows.anchor or ":" in path or any(ord(c) < 32 for c in path):
        raise ToolError("路径不允许")
    if ".." in windows.parts:
        raise ToolError("路径越界")
    if any(p.endswith((" ", ".")) or PureWindowsPath(p).is_reserved() for p in windows.parts):
        raise ToolError("路径不允许")
    if any(protected(part) for part in windows.parts):
        raise ToolError("禁止访问受保护的路径")


def check_root(root: Path) -> None:
    """审批等待期间工作区本身也可能被替换成链接。"""
    try:
        resolved = root.resolve(strict=True)
    except (OSError, RuntimeError):
        raise ToolError("工作区不可用") from None
    if resolved != root or not root.is_dir():
        raise ToolError("工作区已变化")


def resolve_path(root: Path, path: str, *, create: bool = False) -> Path:
    """逐层检查链接和 Windows 目录联接。新文件只允许缺少最后一级。"""
    check_relative(path)
    check_root(root)
    target = root
    parts = Path(path).parts
    for index, part in enumerate(parts):
        target /= part
        try:
            info = target.lstat()
        except FileNotFoundError:
            if create and index == len(parts) - 1:
                return target
            raise ToolError("文件不存在") from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ToolError("不允许访问链接")
        if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
            raise ToolError("不允许访问硬链接")
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ToolError("不是普通文件或目录")
        target = target.resolve(strict=True)
        if not target.is_relative_to(root) or any(protected(p) for p in target.relative_to(root).parts):
            raise ToolError("路径越界或受保护")
    if create:
        raise ToolError("目标已存在")
    return target


def read_bytes(target: Path, limit: int = MAX_FILE_BYTES) -> tuple[bytes, bool]:
    """最多多读一个字节来判断是否截断，不根据文件自报大小分配内存。"""
    if not target.is_file():
        raise ToolError("不是普通文件")
    with target.open("rb") as stream:
        data = stream.read(limit + 1)
    return data[:limit], len(data) > limit


def decode_text(data: bytes, truncated: bool = False) -> str:
    if b"\x00" in data:
        raise ToolError("不是 UTF-8 文本文件")
    try:
        # 字节上限可能刚好落在一个中文字符的中间。
        return codecs.getincrementaldecoder("utf-8")().decode(data, final=not truncated)
    except UnicodeDecodeError:
        raise ToolError("不是 UTF-8 文本文件") from None
