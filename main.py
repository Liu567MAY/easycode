"""在同一事件循环中启动 EasyCode 桌面窗口与异步任务。"""

import asyncio
from argparse import ArgumentParser
from pathlib import Path

from coding_agent.run_log import configure_logging
from coding_agent.runner import AgentRunner
from coding_agent.session.manager import SessionManager
from coding_agent.session.store import SessionStore


PROJECT_ROOT = Path(__file__).resolve().parent


def build_manager(workspace: Path | None = None) -> SessionManager:
    """按可选工作区装配运行器和存储，返回隔离的会话管理器。"""
    root = (workspace or PROJECT_ROOT).expanduser().resolve()
    storage = PROJECT_ROOT / ".easycode"
    if root.is_relative_to(storage):
        raise ValueError("不能使用会话数据目录作为工作区")
    store = SessionStore(root, root=storage / "sessions")
    guard = storage / "protected-workspace.txt"
    if guard.resolve() != guard:
        raise ValueError("工作区保护配置不能通过链接指向其他文件")
    if guard.is_file():
        protected = Path(guard.read_text(encoding="utf-8-sig").strip())
        if not protected.is_absolute():
            raise ValueError("受保护的工作区必须使用绝对路径")
        protected = protected.resolve()
        if root.is_relative_to(protected) or protected.is_relative_to(root):
            raise ValueError("工作区不能与受保护的目录重叠")
    return SessionManager(AgentRunner(root), store)


def main() -> int:
    """读取命令行工作区，装配会话与 Qt 事件循环，无参数，返回退出码。"""
    parser = ArgumentParser(description="EasyCode 桌面编程助手，默认只读，可写模式直接写入，测试需确认")
    parser.add_argument("--workspace", type=Path, help="任务工作区，默认为 main.py 所在目录")
    args = parser.parse_args()
    try:
        manager = build_manager(args.workspace)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    configure_logging()
    from PySide6.QtWidgets import QApplication
    from qasync import QEventLoop

    from gui.controller import Controller
    from gui.styles.theme import apply_style
    from gui.views.window import MainWindow
    from llm.deepseek import MODEL_NAME

    app = QApplication([])
    apply_style(app)
    with QEventLoop(app) as loop:
        asyncio.set_event_loop(loop)
        window = MainWindow(manager.runner.workspace, MODEL_NAME, manager.runner.input_budget)
        controller = Controller(window, manager)
        loop.call_soon(controller.refresh)
        window.show()
        return loop.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
