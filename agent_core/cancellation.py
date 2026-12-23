"""同步任务在安全边界检查由宿主发出的取消信号。"""

from concurrent.futures import CancelledError
from threading import Event


def check_cancelled(cancel_event: Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise CancelledError
