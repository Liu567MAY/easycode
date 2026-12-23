"""在临时工作区中验证真实模型能否通过工具读到随机标记。"""

import asyncio
import logging
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from coding_agent.run_log import configure_logging
from coding_agent.runner import AgentRunner


def show_run_id(run_id: str) -> None:
    print(f"run_id={run_id}", flush=True)


def main() -> int:
    """核对回答中的随机标记，成功返回零，失败返回一。"""
    configure_logging()
    try:
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            # 标记只写入临时文件，防止模型直接从提示词中得到答案。
            marker = secrets.token_hex(16)
            (workspace / "README.md").write_text(f"验收标记为 {marker}", encoding="utf-8")
            runner = AgentRunner(workspace)
            outcome = asyncio.run(runner.run("请调用 read_file 读取 README.md，只回复其中的验收标记。", on_start=show_run_id))
    except OSError:
        print("联调失败：无法准备或清理临时工作区。")
        return 1
    if outcome.status != "success":
        print(f"运行失败：{outcome.reason}")
        return 1
    # 模型正常返回也可能答错标记，联调验收单独记录。
    matched = marker in outcome.result
    level = logging.INFO if matched else logging.WARNING
    logging.getLogger("easycode").log(level, "cli marker_match=%s", matched, extra={"run_id": outcome.run_id})
    if not matched:
        print("联调失败：回答未包含临时文件中的标记")
        return 1
    print("联调通过，模型返回的内容包含临时文件中的随机标记。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
