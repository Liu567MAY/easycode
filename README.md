# EasyCode

EasyCode 是一个用 Python 编写的终端编程助手（Coding Agent Harness）。你可以让它在项目里找代码，沿着调用链追问，再切换到可写模式修改文件、补充测试。退出终端后，可以回到同一个工作区继续对话。

EasyCode 用 **Textual** 展示问答、工具回执和审批窗口，通过 **OpenAI Python SDK** 调用 **DeepSeek**。它默认只读，工具参数由 **Pydantic** 校验。每次运行本地 pytest 前，你都能看到将要执行的命令和工作目录。

## 快速开始

以下命令以 Windows、PowerShell 7.1+ 和 Python 3.10 为例。请在交互式终端运行，例如 PyCharm 的 **Terminal**。普通 Run 输出窗口可能无法正确重绘界面。

```powershell
git clone https://github.com/Liu567MAY/easycode.git
cd easycode
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

已有虚拟环境时可以跳过创建步骤。仓库不包含本地测试目录。安装依赖后，可以先离线检查依赖和命令行入口，无需 API Key。

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe main.py --help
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

每次提交时，EasyCode 会读取工作区根目录的 `AGENTS.md`，将项目约定和工作区路径一起放入系统提示词。同一次任务中的多次模型请求使用相同的约定，下一次提交时重新读取。文件缺失或为空时使用基础提示词，内容超过读取上限时会截断并标记。文件受保护、无法读取或不是 UTF-8 文本时，本次任务会在请求模型前停止。

> 提交任务会调用 DeepSeek API 并消耗额度。即使在只读模式下，模型也会收到工作区路径和加载的 `AGENTS.md` 内容，还可能收到其他文件内容、测试输出以及当前会话的历史。请只在允许发送这些内容的项目中使用。

## 在 EasyCode 自己的仓库试一次

从仓库根目录启动，保持默认的只读模式，依次输入这两个问题。

> 从 main.py 开始，找出我按下回车后，用户消息经过哪些函数才会发给 DeepSeek。请给出文件路径。

> 沿着刚才的调用链，解释第二轮对话为什么不会重复保存第一轮的消息。

想试试写入时，在空闲状态按 **Tab** 切换到可写模式，再提交下面的任务。

> 阅读 coding_agent/session/manager.py，把首次提交时生成会话标题的规则补充到 README 的「会话与快捷键」一节。

可写模式会直接修改文件。建议先保存手头的工作，完成后用 `git diff` 检查改动。在有本地测试的项目里，还可以让 EasyCode 运行 pytest。测试审批窗口默认选中「拒绝」，按 **Tab** 选中「允许一次」后按 **Enter**，或按 **Esc** 拒绝这次操作。

## 工具与权限

| 模式 | 可用工具 | 行为 |
| --- | --- | --- |
| 只读 | `list_dir`、`find_files`、`search_text`、`read_file` | 在工作区内列目录、查找、搜索和读取文件 |
| 两种模式均可用 | `compact` | 请求在本批工具全部回填后总结早期对话，不读写工作区 |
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

- `meta.json` 保存标题、工作区、状态、时间和历次 `run_id`，以及最近一次有效摘要、已覆盖的消息数和校验值。
- `thread.jsonl` 每次运行追加一行，保存运行编号、状态和本轮新增的消息。工具结果的 `tool_call_id` 对应原始调用的 `id`，系统提示词只在请求模型时加入。

恢复时，只回放成功且工具调用完整配对的轮次。摘要与历史不匹配时，从完整可回放记录重新构建上下文。失败和取消的记录留在本地，已执行的工具不会重放，过去的审批也不会复用。

### 长对话如何压缩

每次主请求前，EasyCode 保留最近两批工具结果，将更早的长输出缩短为最多 512 个字符。这个处理只影响发给模型的副本，终端历史和本地原始消息保持完整。

当前模型按 100 万 Token 窗口预留 3.2 万用于输出。系统提示词、摘要、可见消息和工具定义的本地估算合计达到剩余预算的 80% 时，或模型调用 `compact` 时，EasyCode 会尝试合并旧摘要和新覆盖的对话。摘要请求不带工具，会额外消耗 API 额度。没有可压缩的历史时跳过。

同一任务经过多次压缩，主请求仍会保留本轮用户指令原文。只有完整请求的估算 Token 数下降且未超出预算时，才采用新摘要。摘要失败或没有节省 Token 时保留原上下文，本轮等可压缩范围扩大后才再尝试。若仍超出输入预算，本轮停止，可缩短输入或按 **Ctrl+K** 新建会话。只有成功的运行写入原始记录后才持久化摘要。

## 可选的 LangSmith 追踪

追踪默认关闭。已设置 `DEEPSEEK_API_KEY` 后，如需追踪，在启动 EasyCode 的同一个 PowerShell 终端运行以下命令。

```powershell
$env:LANGSMITH_TRACING = "true"
$env:LANGSMITH_API_KEY = Read-Host "LangSmith API Key" -MaskInput
$env:LANGSMITH_PROJECT = "EasyCode"
.\.venv\Scripts\python.exe main.py
```

只有开关为 `true` 且提供了 LangSmith 密钥时才创建客户端。项目名默认为 `EasyCode`，自定义服务地址可设置 `LANGSMITH_ENDPOINT`。要关闭追踪，在下次启动前设置 `$env:LANGSMITH_TRACING = "false"`。

每次调用 `AgentRunner.run()` 对应一条 Trace。可在 LangSmith 按元数据 `session_id` 查看同一会话的多轮运行，按 `run_id` 对照本地日志。CLI 单次运行没有会话编号。展开 Trace 可按 `sequence` 查看模型和工具的先后顺序、耗时、状态及异常类型。模型返回用量时，`llm` 节点会记录输入、输出和总 Token 数。

会话历史在 Runner 执行前读取、返回后保存。读取失败时不会启动模型或创建 Runner Trace。保存失败时，Trace 反映本次执行结果，界面和本地日志会另行提示保存错误。

[追踪模块](coding_agent/tracing.py) 只向 LangSmith 提交上述信息、模型标识和已注册的工具名。提示词、消息正文、源码、工作区路径、工具参数与结果、异常正文和堆栈都不上传。SDK 在后台批量发送，追踪失败可能造成记录缺失，Agent 会继续执行。

## 从源码看一次对话

```text
TUI → SessionManager.send_message()
       ├── SessionStore.read_context() → 创建 Context，恢复原始历史、摘要和边界
       ├── AgentRunner.run()
       │    ├── 填入 Context.system_prompt，创建本轮 Compactor
       │    └── agent_loop() → 向 context.messages 追加用户消息
       │         ├── ① Compactor.auto_compact()  每次主请求前
       │         │    ├── micro_compact() → 从 Context 取请求副本，精简旧工具输出
       │         │    └── 达到阈值或收到 compact 请求 → 按需更新摘要和边界
       │         ├── ② DeepSeek → 追加模型回复，无工具调用则结束循环
       │         └── ③ 逐个执行工具，追加结果，整批完成后回到 ①
       │              └── CompactTool.invoke() → 只标记压缩请求
       ├── SessionStore.append_messages() → 保存本轮新增的原始消息
       └── SessionStore.write_meta() → 运行和消息保存均成功后才更新摘要和边界
```

同一次提交中，Runner、Loop 和压缩器共享一个 [Context](agent_core/context.py)。Loop 只向原始 `messages` 追加消息。[Compactor](agent_core/compactor.py) 精简请求副本，[CompactTool](coding_agent/tools/builtin/compact.py) 只设置同一个压缩器的 `requested` 标记。下一次提交时，SessionStore 根据已保存的记录重新构建 Context。

| 入口 | 关注点 |
| --- | --- |
| [main.py](main.py) · [tui/app.py](tui/app.py) | 组装组件，处理键盘输入、工具回执、审批和取消 |
| [SessionManager](coding_agent/session/manager.py) · [SessionStore](coding_agent/session/store.py) | 切换会话、校验工作区归属、加载历史，运行结束后只保存本轮新增消息 |
| [AgentRunner](coding_agent/runner.py) | 生成运行编号，组装系统提示词和工具注册表，调用 Loop，处理取消、异常和运行追踪 |
| [Context](agent_core/context.py) | 保留原始消息，按摘要覆盖范围构建模型请求 |
| [Compactor](agent_core/compactor.py) · [compact 工具](coding_agent/tools/builtin/compact.py) | 精简早期工具输出，按预算或模型请求更新摘要 |
| [Agent Loop](agent_core/loop.py) · [工具分派](agent_core/tools/invocation.py) | 按顺序执行工具，把结果和调用编号交还模型 |
| [DeepSeek 适配层](llm/deepseek.py) · [内置工具](coding_agent/tools/builtin/) | 查看模型请求格式和各个工具的具体实现 |

TUI、Runner 和 Loop 共用一个事件循环，同一时间只接受一个任务。当前模型配置为 `deepseek-flash`，单次请求超时 45 秒，每次任务最多执行 40 轮工具调用。

### 验证真实模型调用

设置好密钥后，可以单独运行只读的 [CLI 联调入口](cli.py)。此步骤会消耗 API 额度。

```powershell
.\.venv\Scripts\python.exe cli.py
```

CLI 会在临时工作区写入一份带随机标记的 README，要求模型调用 `read_file`，然后核对回答中是否包含标记。它不写入 TUI 会话。排查问题时，可用终端显示的 `run_id` 在 `logs/harness.log` 中定位本次运行。
