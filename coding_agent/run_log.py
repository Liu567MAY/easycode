"""配置本地运行日志，避免异常信息泄露敏感内容。"""

import logging
import traceback
from pathlib import Path


def configure_logging() -> None:
    """为命令行和终端界面配置同一份日志，避免重复添加写入器。"""
    logger = logging.getLogger("easycode")
    if logger.handlers:
        return
    log_path = Path(__file__).resolve().parents[1] / "logs" / "harness.log"
    log_path.parent.mkdir(exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s run_id=%(run_id)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def log_unexpected(log: logging.LoggerAdapter, exc: Exception) -> None:
    """记录异常类型和调用位置，省略可能包含敏感数据的异常正文。"""
    frames = traceback.extract_tb(exc.__traceback__)
    stack = "\n".join(f"{Path(f.filename).name}:{f.lineno} in {f.name}" for f in frames)
    log.error("unexpected=%s\n%s", type(exc).__name__, stack)
