"""检查终端环境，配置日志并启动交互界面。"""

import sys
from argparse import ArgumentParser
from pathlib import Path

from coding_agent.run_log import configure_logging


if __name__ == "__main__":
    parser = ArgumentParser(description="EasyCode 编程助手，默认只读，可写模式直接写入，运行测试前需确认")
    parser.add_argument("--workspace", type=Path, default=Path.cwd(), help="任务工作区，默认为当前目录")
    args = parser.parse_args()
    # 普通运行窗口可能把界面的局部重绘当成新行追加。
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        workspace = str(args.workspace).replace("'", "''")
        command = rf".\.venv\Scripts\python.exe main.py --workspace '{workspace}'"
        parser.exit(1, f"EasyCode 需要交互式终端。请在 PyCharm 的 Terminal 中进入项目根目录，用 PowerShell 运行：\n{command}\n")
    configure_logging()
    from coding_agent.runner import AgentRunner
    from coding_agent.session.manager import SessionManager
    from coding_agent.session.store import SessionStore
    from tui.app import EasyCodeApp

    manager = SessionManager(AgentRunner(args.workspace), SessionStore(args.workspace))
    EasyCodeApp(manager).run()
