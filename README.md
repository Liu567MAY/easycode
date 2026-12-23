# EasyCode

EasyCode 是一个用 Python 编写的终端编程助手（Coding Agent Harness）。你可以让它在项目里找代码，沿着调用链追问，再切换到可写模式修改文件、补充测试。退出终端后，可以回到同一个工作区继续对话。

<p align="center">
  <img src="tui/receipt.png" width="640" alt="EasyCode 代码茶铺插画，展示从提问到读取 README、回答启动方式的过程">
</p>

EasyCode 用 **Textual** 展示问答、工具回执和审批窗口，通过 **OpenAI Python SDK** 调用 **DeepSeek**。它默认只读，工具参数由 **Pydantic** 校验。每次运行本地 pytest 前，你都能看到将要执行的命令和工作目录。

## 快速开始

以下命令以 Windows、PowerShell 7.1+ 和 Python 3.10 为例。请在交互式终端运行，例如 PyCharm 的 **Terminal**。普通 Run 输出窗口可能无法正确重绘界面。

```powershell
git clone https://github.com/Liu567MAY/easycode.git
cd easycode
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

已有虚拟环境时可以跳过创建步骤。想先离线验证项目，可以直接运行测试，无需 API Key。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

### 启动对话

在当前终端设置环境变量，输入密钥时字符会被遮挡。已经设置 `DEEPSEEK_API_KEY` 时，直接运行第二行即可。

```powershell
$env:DEEPSEEK_API_KEY = Read-Host "DeepSeek API Key" -MaskInput
.\.venv\Scripts\python.exe main.py
```

默认工作区为启动目录。要让 EasyCode 操作另一个项目，请指定它的根目录。

```powershell
.\.venv\Scripts\python.exe main.py --workspace "D:\demo"
```

> 提交任务会调用 DeepSeek API 并消耗额度。模型可能收到工作区路径、读取的文件内容、测试输出以及当前会话的历史。请只在允许发送这些内容的项目中使用。

## 在 EasyCode 自己的仓库试一次

从仓库根目录启动，保持默认的只读模式，依次输入这两个问题。

> 从 main.py 开始，找出我按下回车后，用户消息经过哪些函数才会发给 DeepSeek。请给出文件路径。

> 沿着刚才的调用链，解释第二轮对话为什么不会重复保存第一轮的消息。

想试试写入时，在空闲状态按 **Tab** 切换到可写模式，再提交下面的任务。

> 先检查 tests/test_session.py，再补一个测试，验证会话标题只取首条消息的前 40 个字符。完成后请求运行 pytest。

可写模式会直接修改文件。建议先保存手头的工作，完成后用 `git diff` 检查改动。测试审批窗口默认选中「拒绝」，按 **Tab** 选中「允许一次」后按 **Enter**，或按 **Esc** 拒绝这次操作。

## 工具与权限

| 模式 | 可用工具 | 行为 |
| --- | --- | --- |
| 只读 | `list_dir`、`find_files`、`search_text`、`read_file` | 在工作区内列目录、查找、搜索和读取文件 |
| 可写 | 额外启用 `edit_file`、`write_file` | 直接替换唯一匹配的文本或新建文件，新建时拒绝覆盖已有文件 |
| 可写且本次已批准 | `run_tests` | 在工作区运行预设的 pytest 命令，模型不能指定命令、参数或工作目录 |

文件工具使用相对路径，拒绝越界路径、链接和受保护的文件。运行 pytest 会执行项目代码，请只在可信工作区批准。运行中不能切换读写模式或会话。

## 会话与快捷键

首次提交自动创建会话，顶部显示会话编号。重启后，在原工作区输入 `/sessions`，再用列表里的编号恢复对话，例如 `/resume sess-123456abcdef`。这两个命令在本地执行，不调用模型。

| 操作 | 作用 |
| --- | --- |
| **Enter** | 提交任务，在当前会话继续提问 |
| **Tab** 或点击模式标签 | 空闲时切换读写模式，保留草稿 |
| **Ctrl+K** | 新建会话并清空草稿，原会话仍可恢复 |
| **Ctrl+R** | 清屏，保留草稿和当前对话上下文 |
| **PgUp / PgDn** | 翻阅问答或审批预览 |
| **Esc** | 拒绝当前审批，模型会收到拒绝结果 |
| **Ctrl+C** | 取消整轮任务，等待请求、工具和进程收尾 |
| **Ctrl+Q** | 退出终端界面 |

**取消不会撤销已完成的写入。** 等待模型时，EasyCode 会取消本地请求并关闭客户端，服务端仍可能继续推理或计费。已启动的 pytest 主进程会被终止并回收。

### 本地保存了什么

每个会话绑定工作区绝对路径，数据以**明文**保存在 `~/.easycode/sessions/<会话编号>/`。文件中可能含有源码和测试输出，请妥善保管。

- `meta.json` 保存标题、工作区、状态、时间和历次 `run_id`。
- `thread.jsonl` 每次运行追加一行，保存运行编号、状态和本轮新增的消息。工具结果的 `tool_call_id` 对应原始调用的 `id`，系统提示词只在请求模型时加入。

恢复时，只把成功且工具调用完整配对的轮次发给模型。失败和取消的记录留在本地，已执行的工具不会重放，过去的审批也不会复用。对话变长时，可以按 **Ctrl+K** 开始新的会话。

## 从源码看一次对话

```text
TUI → SessionManager.send_message() → AgentRunner.run() → agent_loop()
                                              │               ├── DeepSeek
                                              │               └── ToolRegistry
                                              └── SessionStore
```

| 入口 | 关注点 |
| --- | --- |
| [main.py](main.py) · [tui/app.py](tui/app.py) | 组装组件，处理键盘输入、工具回执、审批和取消 |
| [SessionManager](coding_agent/session/manager.py) · [SessionStore](coding_agent/session/store.py) | 切换会话、校验工作区归属、读写历史 |
| [AgentRunner](coding_agent/runner.py) | 为本轮创建工具注册表，加载历史，结束后仅保存增量 |
| [Agent Loop](agent_core/loop.py) · [工具分派](agent_core/tools/invocation.py) | 按顺序执行工具，把结果和调用编号交还模型 |
| [DeepSeek 适配层](llm/deepseek.py) · [内置工具](coding_agent/tools/builtin/) | 查看模型请求格式和各个工具的具体实现 |

TUI、Runner 和 Loop 共用一个事件循环，同一时间只接受一个任务。当前模型配置为 `deepseek-flash`，单次请求超时 45 秒，每次任务最多执行 40 轮工具调用。

### 验证真实模型调用

设置好密钥后，可以单独运行只读的 [CLI 联调入口](cli.py)。此步骤会消耗 API 额度。

```powershell
.\.venv\Scripts\python.exe cli.py
```

CLI 会在临时工作区写入一份带随机标记的 README，要求模型调用 `read_file`，然后核对回答中是否包含标记。它不写入 TUI 会话。排查问题时，可用终端显示的 `run_id` 在 `logs/harness.log` 中定位本次运行。
