"""执行宿主固定的本地 pytest 命令，不接受模型提供的命令行参数。"""

import asyncio
import json
import os
import shlex
import subprocess
import sys
from contextlib import suppress

from agent_core.cancellation import check_cancelled
from agent_core.tools.base import ToolError
from coding_agent.tools.approval import confirm
from coding_agent.tools.base import WorkspaceTool
from coding_agent.workspace import ToolArgs, check_root


TEST_COMMAND = (
    sys.executable, "-I", "-B", "-X", "utf8", "-m", "pytest", "-q",
    "-p", "no:cacheprovider", "--rootdir=.", "--confcutdir=.", ".",
)
TIMEOUT_SECONDS = 120
OUTPUT_BYTES = 8192


class RunTestsArgs(ToolArgs):
    """只接受空对象。"""


class RunTestsTool(WorkspaceTool[RunTestsArgs]):
    name = "run_tests"
    description = "经宿主确认后运行预设的本地 pytest，返回退出码和摘要。"
    params_model = RunTestsArgs

    def _check_directory(self) -> os.stat_result:
        check_root(self.workspace)
        return self.workspace.stat()

    async def execute(self, params: RunTestsArgs) -> str:
        root = self.workspace
        directory = await asyncio.to_thread(self._check_directory)
        command = TEST_COMMAND
        display = subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)
        preview = f"工作区 {root}\n运行本地测试（将执行项目代码）\n{display}"
        await confirm(self.approve, preview, self.cancel_event)
        if not os.path.samestat(directory, await asyncio.to_thread(self._check_directory)):
            raise ToolError("审批后测试目录已变化")
        # 不继承密钥、PYTEST_ADDOPTS 或自动加载的外部插件。
        allowed = {"PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "WINDIR", "SYSTEMDRIVE"}
        env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        check_cancelled(self.cancel_event)
        process = await asyncio.create_subprocess_exec(
            *command, cwd=root, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
        )
        tail = bytearray()
        truncated = False

        async def drain() -> None:
            """持续排空管道防止阻塞，只在内存里保留包含测试摘要的末尾。"""
            nonlocal truncated
            while chunk := await process.stdout.read(4096):
                tail.extend(chunk)
                if len(tail) > OUTPUT_BYTES:
                    truncated = True
                    del tail[:-OUTPUT_BYTES]

        reader = asyncio.create_task(drain())
        timed_out = False
        loop = asyncio.get_running_loop()
        deadline = loop.time() + TIMEOUT_SECONDS
        try:
            while process.returncode is None:
                if self.cancel_event is not None and self.cancel_event.is_set():
                    break
                remaining = deadline - loop.time()
                if remaining <= 0:
                    timed_out = True
                    break
                # 短暂等待进程退出，定期检查与文件工具共用的取消信号。
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(process.wait(), timeout=min(0.1, remaining))
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            try:
                await asyncio.wait_for(reader, timeout=1)
            except asyncio.TimeoutError:
                truncated = True
            await process.wait()
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise ToolError("测试已启动，取消后已回收进程")
        return json.dumps({
            "exit_code": process.returncode, "timed_out": timed_out,
            "summary": tail.decode("utf-8", errors="replace").strip(),
            "truncated": truncated,
        }, ensure_ascii=False)
