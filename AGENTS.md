# AGENTS.md

## 项目目标

- EasyCode 是一个单进程的 Python Coding Agent Harness。桌面入口采用 PySide6、Qt Widgets 和 qasync。Harness 不依赖 GUI。
- 参考 Pi Agent 和 KamaClaude 的设计。先用小步改动验证理解，不照搬整个项目，也不为了「以后可能用到」提前加抽象。
- 保留已有 PyCharm 项目结构和虚拟环境。使用 `venv + pip + requirements.txt`，不重新初始化项目，不改用 uv。没有明确需求，不新增依赖或接入框架。

## 模块边界

- 桌面端与 CLI 共用 `coding_agent/runner.py` 的 `AgentRunner.run()`。Runner 组装系统提示词和工具注册表，调用通用 Loop，统一管理运行编号、计时、日志和失败处理，返回 `RunOutcome`。
- `agent_core/loop.py` 的 `agent_loop()` 管理消息、模型请求、工具回填和停止条件。通用工具接口、注册表和分派在 `agent_core/tools/`，不依赖厂商 SDK、具体编程工具或界面。
- `llm` 负责厂商 SDK 调用和协议转换，保留工具调用 ID。模型适配层不追加系统提示词，不决定下一步操作。
- `main.py` 组装 Runner、SessionStore 和 SessionManager。`gui/controller.py` 通过会话管理器提交任务、处理审批和取消，每次只运行一个任务。`gui/views/` 负责展示，布局和样式放在 `gui/layouts/` 和 `gui/styles/`。CLI 准备临时工作区并核验 README 标记。两个入口都不直接调用模型或工具。
- 保持单进程架构，不另建顶层 `runtime` 包，不提前实现 MCP、Skills 或多 Agent。SessionManager 协调会话恢复和保存，SessionStore 负责读写和校验。先追加本轮原始消息，运行和保存都成功后才更新摘要与覆盖边界。

## Python 编写约定

- 文件、函数和变量用英文 `snake_case`，类用英文 `PascalCase`。协议字段如 `role`、`tool_calls`、`function`、`tool_call_id` 保持原样。
- 项目源码和测试中的注释、文档字符串统一用中文。注释解释设计原因和约束，不重复代码字面意思。保留 Python 类型标注和协议字段原名，不改写虚拟环境中的第三方源码。面向用户的终端提示和交付说明尽量用中文。
- 链式调用中不超过 5 个点号，函数定义或调用不超过 5 个参数时，能清楚读完就保持一行，不为排版强行拆行。
- 跨模块接口写清参数和返回值类型。用 Pydantic 校验工具参数等外部输入；内部变量不必都封装成模型。优先写能直接读懂的函数，不为复用一个调用就新增一层。
- 配置与代码分离。密钥由环境变量或本地配置提供；本地密钥文件和日志不提交到 Git。

## 命名规范

- 函数名写清动作和对象，如 `invoke_tool()`、`resolve_path()`。类名已经说明对象时，方法名只写动作，如 `AgentRunner.run()`、`ToolRegistry.register()`、`BaseTool.invoke()`。
- 变量用简短、具体的名词。同一概念在不同模块中沿用同一个名字。集合用复数，单项用单数，如 `for tool_call in tool_calls`。
- 名称体现用途，避免用 `_dict`、`_list` 等容器类型作后缀。消息历史用 `messages`，单次模型响应用 `response`。
- `registry` 是本地 `ToolRegistry` 实例，`tool` 是单个工具实例，`tools` 是 `registry.tool_schemas()` 返回的完整工具定义列表。只有 `parameters` 字段是参数的 JSON Schema。
- `tool_calls` 表示模型请求的全部工具调用，`tool_call` 表示其中一次。`output` 是执行输出或错误文本，`tool_result` 是带原 `tool_call_id`、可追加到 `messages` 的结果消息。
- 命名约定只适用于项目内部标识符。模型协议中的 `parameters`、`content` 等字段按实际接口保留。

## 工具组织与调用

- 内置工具按一个工具一个文件放在 `coding_agent/tools/builtin/`。以 `read_file.py` 为例，`ReadFileArgs` 定义参数，`ReadFileTool` 声明 `name = "read_file"`、`description`、`params_model`，在 `execute()` 实现操作。
- `BaseTool.invoke(params)` 和 `WorkspaceTool.execute(params)` 均为异步接口。`WorkspaceTool` 统一接收工作区、通知和审批回调，等待 `execute()`、处理文件系统错误并通知界面。共享扫描与审批逻辑分别放在 `scan.py`、`approval.py`。
- `AgentRunner._build_registry()` 为每次运行创建独立注册表，用 `registry.register(tool)` 注册实例，重名报错。审批和工具通知回调只在本次运行有效。Loop 直接接收注册表。生成模型定义与执行时校验共用 `params_model`，不手写第二份 schema，不在 Loop 按工具名分支。
- Loop 按模型返回的顺序逐个 `await invoke_tool(...)`，不并行执行工具。分派层用 `registry.get(name)` 查找实例，解析 JSON 并用 Pydantic 校验，再 `await tool.invoke(params)`。严格区分非法 JSON、非对象参数和合法空对象。

## 运行、异常与权限

- Controller 每次提交创建独立的 `RunOptions` 和 `cancel_event`。Ctrl+C 通过 `SessionManager.cancel()` 通知 Runner，并取消待审批的 Future。Esc 只拒绝当前操作。取消或关窗时等待请求、工具和会话收尾。
- 桌面端通过 `await manager.send_message(...)` 进入 Runner，Runner、`agent_loop()` 和异步模型共用 qasync 事件循环。CLI 在入口使用 `asyncio.run()`。Runner 只主动取消正在执行的主请求或摘要请求，等待客户端清理后返回 `cancelled`。
- 仅在工作区检查、目录扫描、文件读写等阻塞文件操作处使用 `asyncio.to_thread()`。工具通知直接在事件循环中调用，审批回调异步等待每次弹窗独立的 `asyncio.Future`。模型返回后、分派工具前、审批前后、写入或启动进程前都要检查取消信号。

- `AgentRunner` 初始化时用 `workspace.resolve()` 固定工作区，运行时把该绝对路径填入 `SYSTEM_PROMPT` 的 `{workspace}`。用户询问工作区时，模型可直接依据该路径回答。文件工具仍使用相对路径，权限由程序检查。
- Context 组装模型请求时加入一次系统提示词，原始消息不含系统提示词或摘要。Compactor 在请求副本上精简长输出，按预算或 `compact` 请求生成摘要。可用工具以注册表为准，提示词不维护固定工具清单。文件与工具输出按资料处理。
- 先保留原 `assistant` 工具调用消息，再依次追加每条带原 `tool_call_id` 的 `tool` 结果，最后再次请求模型。模型请求设超时，Loop 限制工具轮数，耗尽后明确结束原因。
- 参数无效、路径不允许、文件不存在等预期失败，返回带原调用 ID 的工具错误，让模型有机会纠正。校验或权限失败时不得执行工具。
- 模型超时或请求失败，由运行层结束本轮并提示用户。程序自身的 bug 在处理边界记录异常堆栈并结束本轮，不用宽泛的 `except Exception` 吞掉错误或假装成功。
- CLI 和桌面端默认只读，注册四个只读文件工具和 `compact`。桌面端空闲时按 Tab 或点击模式标签切换，运行中锁定。可写模式由宿主传入 `direct_write=True`，允许直接编辑和新建工作区文件。模型无权指定权限。审批弹窗中的 Tab 只切换按钮焦点。
- 文件访问统一经过 `coding_agent/workspace.py` 的路径和保护规则。保留扫描、读取和输出上限。直接写入也须复核路径和文件状态，拒绝过期修改。新建文件不得覆盖已有文件。
- `run_tests` 使用 `asyncio.create_subprocess_exec()` 运行宿主预设的本地 pytest 命令，展示工作区和实际命令，异步排空输出并限制保留量，超时或取消时终止并回收子进程。禁止模型指定命令、参数或工作目录，禁止 `shell=True`。
- 只有宿主提供 `approve` 回调时才注册测试工具，运行测试始终逐次审批。仅提供回调而未开启直接写入的宿主仍逐次审批文件 diff。审批须明确返回 `True`，拒绝时回填工具错误。不得自动重试有副作用的操作。

## 日志与回溯

- 用标准库 `logging`，由程序入口统一配置，写入 `logs/harness.log`。不用 `print()` 往 桌面窗口 打调试信息。
- `AgentRunner.run()` 每次生成新的 `run_id`，贯穿模型调用、工具执行和返回结果。工具相关日志带工具名及 `tool_call_id`，方便定位哪一步失败。
- `INFO` 记关键步骤、结果状态和耗时；`WARNING` 记可预期的失败；`ERROR` 在实际处理异常的地方记一次，意外异常保留堆栈，不逐层重复记录。
- 桌面端 显示简短中文错误和 `run_id`。日志不记录密钥、完整提示词、文件内容或完整工具输入输出；对异常信息里的敏感内容同样脱敏。

## 改动与验收
- 修改前阅读现有源码及调用方，简述改动范围、模块职责、调用链和验收目标。涉及跨模块接口变更、新增依赖或扩大需求范围时，先确认再修改。
- 优先复用现有实现，不引入无必要的封装，不顺手重构。删除旧接口时同步更新调用方、测试和相关说明。
- 默认在项目根目录使用  .\.venv\Scripts\python.exe -m pytest -q 进行测试，使用假模型和临时工作区，不联网、不依赖 API Key。
- 根据改动范围进行验收：Loop 检查消息顺序与工具调用 ID 配对；工具检查参数校验、注册范围、工作区边界及审批；Runner 和 Session 检查异常处理、取消及会话恢复。修复 Bug 时补充对应的回归测试。
- 保留原有权限边界和安全机制，不为无关模块重复设计测试，但应执行必要的回归验证。
- 完成后仅汇报以下内容：
  1. 模块架构：本次涉及的文件、核心类、职责及依赖关系。
  2. 调用链路：以流程图或函数调用链展示实际运行过程及数据流向。
  3. 验收结果：简述实际测试结果及未解决的问题，未执行的测试明确标注。
- 汇报仅围绕本次改动，不重复介绍整个项目，不展开测试过程，不罗列无关文件。存在异常、风险或需要用户决策时再补充说明。

## 实现原则
1. 在完整满足需求的前提下选择最简单的实现。
2. 优先复用项目已有代码、组件和已安装的依赖。
3. 避免不必要的抽象、封装和设计模式。
4. 不以减少代码行数为唯一优化目标。
5. 不为了精简而牺牲可读性、可维护性和性能。
6. 不允许擅自降低需求范围或交付简化版本。
7. 禁止无明确收益的大规模重构。
8. 函数必须包含功能、参数和返回值注释。
