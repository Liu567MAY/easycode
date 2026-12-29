# EasyCode 源码调用链

从 [main()](main.py#L36) 开始，沿着一次提问读到原始消息和摘要落盘，再看下一次提问如何接上历史。

**为什么从 `main()` 开始？** 只追踪一轮任务时，入口是 `SessionManager.send_message()`。从那里往下读，`self.runner`、`self.store` 和工作区都已经准备好了。要看清谁创建这些对象、会话目录如何确定，需要先读 `main()` 和 `build_manager()`。

**启动和提交之间隔着一次事件调度。** `main()` 先安排会话列表刷新，再启动事件循环。等宿主收到提问后，才调用 `await manager.send_message(prompt, options)`。按下面的路线读，可以分清哪些函数在启动时执行，哪些函数每轮都会执行。

| 想跟哪条路径 | 阅读顺序 |
| --- | --- |
| 第一次直接提问 | [启动 1–10](#start) → [列表 11–14](#list) → [提交 24–30](#send) → [恢复 Context 31–41](#history) → [Runner 42–50](#runner) |
| 新建或续聊 | [显式新建 15–17](#create) 或 [恢复已有会话 18–23](#restore) → [提交 24](#send) |
| 主请求与工具循环 | [组装请求 51–61](#request) → [按需摘要 62–70](#compact) → [主请求 71–77](#model) → [工具 78–87](#tools) → 回到第 54 步 |
| 模型给出最终回答 | [返回结果 88–91](#outcome) → [保存 92–105](#save) → [查询用量和历史 106–108](#queries) |
| 看特殊分支或打断点 | [审批、取消与失败 109–117](#stop) · [三轮离线用例](#example) |

表中的文件链接相对于项目根目录。行号对应函数定义或关键调用点。若编辑器只打开文件，可在 PyCharm 中按 `Ctrl+G` 输入所列行号。

<a id="start"></a>

## 1. 从 `main()` 看三个对象在哪里创建

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 1 | [main.py (line 67)](main.py#L67) | 直接运行 `main.py` 时，`__main__` 分支执行 `raise SystemExit(main())`，从这里进入 `main()`。 |
| 2 | [main.py (line 36)](main.py#L36) | `main()` → `parse_args()` → `build_manager(args.workspace)`。先看工作区参数传到哪里。 |
| 3 | [main.py (line 16)](main.py#L16) | `build_manager()` 解析绝对路径。默认用 `main.py` 所在目录，拒绝位于 `.easycode/` 内的工作区。如果配置了 `protected-workspace.txt`，也会拒绝与受保护目录重叠的路径。 |
| 4 | [main.py (line 22)](main.py#L22) | `SessionStore(root, root=storage / "sessions")`。第一个参数是工具工作区，第二个参数固定为项目根目录下的 `.easycode/sessions/`。 |
| 5 | [store.py (line 30)](coding_agent/session/store.py#L30) | `SessionStore.__init__()` 保存 `workspace` 和 `root`，检查会话根目录是否被链接重定向。 |
| 6 | [main.py (line 33)](main.py#L33) | `return SessionManager(AgentRunner(root), store)`。Python 先构造内层的 Runner，再调用外层的 Manager。 |
| 7 | [runner.py (line 64)](coding_agent/runner.py#L64) | `AgentRunner.__init__()` 固定工作区，将默认模型函数 `llm.deepseek.complete` 存入 `self._model`。 |
| 8 | [manager.py (line 63)](coding_agent/session/manager.py#L63) | `SessionManager.__init__()` 保存 `self.runner` 和 `self.store`。现在 `current is None`，尚未选择或创建会话。 |
| 9 | [run_log.py (line 8)](coding_agent/run_log.py#L8) | 回到 `main()`，调用 `configure_logging()`，日志写入项目根目录下的 `logs/harness.log`。 |
| 10 | [main.py (line 61)](main.py#L61) | `main()` → `loop.call_soon(controller.refresh)` → `loop.run_forever()`。事件循环启动后先处理列表刷新，稍后由宿主单独提交提问。 |

**从这里开始按事件分支。** 启动时先列出会话。第一次直接提问可从列表跳到 [提交任务](#send)。显式新建与恢复已有会话是两条可选路径。

<a id="list"></a>

## 2. 启动时列出历史会话

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 11 | [manager.py (line 119)](coding_agent/session/manager.py#L119) | 宿主请求列表 → `SessionManager.list_sessions()` → `_operation()` → `asyncio.to_thread(self.store.list_sessions)`。 |
| 12 | [store.py (line 89)](coding_agent/session/store.py#L89) | `SessionStore.list_sessions()` 遍历 `sess-*` 目录，逐个调用 `read_meta(directory.name)`。 |
| 13 | [store.py (line 76)](coding_agent/session/store.py#L76) | `read_meta()` → [`_path()`](coding_agent/session/store.py#L37) → `Session.model_validate_json()`。检查文件位置、会话 ID 和所属工作区。 |
| 14 | [model.py (line 47)](coding_agent/session/model.py#L47) | 校验元数据时，`Session.validate_summary()` 清除类型损坏的摘要字段。列表跳过不可读或归属不符的会话，按更新时间倒序返回。 |

列表查询只读 `meta.json`，不会选中最近的会话，也不会加载 `thread.jsonl`。

<a id="create"></a>

## 3. 显式新建 Session（可选）

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 15 | [manager.py (line 87)](coding_agent/session/manager.py#L87) | `SessionManager.create()` 进入 `_operation()`，用当前工作区构造空白会话。 |
| 16 | [model.py (line 22)](coding_agent/session/model.py#L22) | `Session(...)` 生成会话 ID、时间和空的 `run_ids`，初始状态为 `waiting_for_input`。 |
| 17 | [manager.py (line 91)](coding_agent/session/manager.py#L91) | `create()` → `store.write_meta(session)`。写入 `meta.json` 成功后，才将新会话赋给 `self.current`。 |

此时没有用户消息。下一次提问进入 [提交任务](#send)。

<a id="restore"></a>

## 4. 恢复已有 Session（可选）

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 18 | [manager.py (line 112)](coding_agent/session/manager.py#L112) | `SessionManager.switch(session_id)` → `asyncio.to_thread(self._restore, session_id)`。 |
| 19 | [manager.py (line 102)](coding_agent/session/manager.py#L102) | `_restore()` → `store.read_meta(session_id)`。先取出已保存的会话及摘要字段。 |
| 20 | [manager.py (line 105)](coding_agent/session/manager.py#L105) | 若状态仍为 `active`，通过 `store.read_runs()` 重建运行编号，恢复为 `waiting_for_input`，调用 `write_meta()` 修复索引。 |
| 21 | [manager.py (line 95)](coding_agent/session/manager.py#L95) | `_read_history()` → `store.read_context()`，按[回放规则](#history)重建 Context，再用 `micro_compact()` 和 `estimate_tokens(visible, [])` 估算可见历史用量。 |
| 22 | [model.py (line 128)](coding_agent/session/model.py#L128) | `SessionSnapshot.from_history()` 遍历完整可回放消息，只将每轮提问与最终回答配成一对，同时带回估算值和有效摘要边界。 |
| 23 | [manager.py (line 116)](coding_agent/session/manager.py#L116) | `switch()` 拿到快照后才更新 `current`。历史读取失败时，仍保留原会话。 |

`switch()` 只读取本地历史，不重放工具。后续提问会再次调用 `read_context()`，用可回放的完整原文重建本轮上下文。

<a id="send"></a>

## 5. 提交一次提问，激活 Session

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 24 | [manager.py (line 145)](coding_agent/session/manager.py#L145) | `SessionManager.send_message(prompt, options)` 是一次提交的入口。依次读 `_begin_turn()`、`_run_turn()`、`_finish_turn()`。 |
| 25 | [manager.py (line 72)](coding_agent/session/manager.py#L72) | `_operation()` 拒绝并发提交，核对 Runner 和 Store 的工作区，设置 `_busy = True`。独占范围一直持续到落盘结束。 |
| 26 | [manager.py (line 148)](coding_agent/session/manager.py#L148) | 保存这次 [`RunOptions`](coding_agent/runner.py#L40) 的取消信号。宿主未传入选项时使用默认只读配置。 |
| 27 | [manager.py (line 159)](coding_agent/session/manager.py#L159) | `_begin_turn(prompt)` 取 `self.current`。首次直接提问时在这里调用 `Session(...)`，无需先调用 `create()`。 |
| 28 | [model.py (line 34)](coding_agent/session/model.py#L34) | `Session.begin(prompt)` 用提问前 40 个字符补全空标题，设置 `status = "active"`。 |
| 29 | [store.py (line 47)](coding_agent/session/store.py#L47) | `_begin_turn()` → `store.write_meta(session)`。先写入运行中状态，沿用原摘要。若失败，调用方恢复标题和空闲状态，结束本次提交。 |
| 30 | [manager.py (line 171)](coding_agent/session/manager.py#L171) | 保存成功后更新 `current`，返回 [`_Turn(session, prompt)`](coding_agent/session/manager.py#L21)。它还会记录本轮的 `context`、`history_length` 和 `run_id`。 |

`Session` 对应一次可持续多轮的会话。`_Turn` 只跟随一次 `send_message()`。一次提交中可以有多轮模型请求。

<a id="history"></a>

## 6. 从原始运行记录恢复 Context

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 31 | [manager.py (line 173)](coding_agent/session/manager.py#L173) | `_run_turn()` → `store.read_context(turn.session)`。若提交已被取消，跳过这次读盘，把取消信号交给 Runner。 |
| 32 | [store.py (line 123)](coding_agent/session/store.py#L123) | `SessionStore.read_context(session)` 先调用 `read_messages(session.id)`，再决定已保存的摘要能否使用。 |
| 33 | [store.py (line 113)](coding_agent/session/store.py#L113) | `read_messages()` → `read_runs()`。按运行顺序筛选历史，先不应用摘要。 |
| 34 | [store.py (line 100)](coding_agent/session/store.py#L100) | `read_runs()` → `read_meta()` → `_path()`。逐行读取 `thread.jsonl`，用 `SessionRun.model_validate_json()` 解析，损坏的行跳过。 |
| 35 | [model.py (line 64)](coding_agent/session/model.py#L64) | `SessionRun.is_replayable()` 只接受成功的完整一轮，要求从用户消息开始，以助手的有效最终回答结束。 |
| 36 | [model.py (line 89)](coding_agent/session/model.py#L89) | `_paired(calls, results)` 按顺序检查每批工具调用和结果。调用 ID 必须唯一，且与相邻结果的 `tool_call_id` 对应。 |
| 37 | [store.py (line 118)](coding_agent/session/store.py#L118) | `messages.extend(run.messages)` 将符合条件的整轮消息加入原始历史，保留工具调用与结果正文。 |
| 38 | [store.py (line 126)](coding_agent/session/store.py#L126) | `read_context()` 检查摘要非空、`0 < end < len(messages)`。还会核对保留区间第一条消息，避免把 `tool` 结果和它的调用拆开。 |
| 39 | [store.py (line 21)](coding_agent/session/store.py#L21) | `_summary_digest()` 对摘要和 `messages[:end]` 计算校验值，防止历史变化后同一边界覆盖了别的内容。 |
| 40 | [store.py (line 132)](coding_agent/session/store.py#L132) | 校验通过返回带摘要及边界的 `Context`。校验失败返回 `Context(messages=messages)`，保留全部可回放的原文。 |
| 41 | [manager.py (line 180)](coding_agent/session/manager.py#L180) | `_run_turn()` 保存 `turn.history_length = len(turn.context.messages)`。在追加本轮提问之前记录这个下标。 |

**两个下标看不同的问题。** `history_length` 决定本轮最后追加哪几条原文。`compacted_until` 决定本次主请求从哪条原文开始保留。二者都以可回放原始消息为单位。

<a id="runner"></a>

## 7. AgentRunner 接纳任务并组装运行环境

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 42 | [manager.py (line 182)](coding_agent/session/manager.py#L182) | `_run_turn()` → `runner.run(turn.prompt, turn.context, options, session_id=turn.session.id, on_start=turn.start)`。 |
| 43 | [runner.py (line 147)](coding_agent/runner.py#L147) | `AgentRunner.run()` 生成 `run_id`，调用 [`start_trace()`](coding_agent/tracing.py#L34)。若 Runner 已忙，结束追踪并返回失败，不调用 `on_start`。 |
| 44 | [manager.py (line 30)](coding_agent/session/manager.py#L30) | Runner 接纳后，`on_start(run_id)` 回调到 `_Turn.start()`，把运行编号同时记入本轮和 `session.run_ids`。 |
| 45 | [runner.py (line 92)](coding_agent/runner.py#L92) | `run()` → `_build_system_prompt()` → `resolve_path()`、`read_bytes()`、`decode_text()`。组装工作区与可选的 `AGENTS.md` 约定。 |
| 46 | [runner.py (line 179)](coding_agent/runner.py#L179) | 将返回值赋给 `context.system_prompt`。同一任务里的工具循环复用它，下一次提交重新读取约定。 |
| 47 | [runner.py (line 182)](coding_agent/runner.py#L182) | `run()` → `Compactor(self.input_budget)` 创建本轮独立压缩器，再调用 `_build_registry(compactor, options)`。 |
| 48 | [runner.py (line 114)](coding_agent/runner.py#L114) | `_build_registry()` → [`ToolRegistry.register()`](agent_core/tools/registry.py#L10)。默认注册四个只读文件工具和 `CompactTool(compactor)`。 |
| 49 | [runner.py (line 121)](coding_agent/runner.py#L121) | 有直接写入权限或审批回调时注册编辑、新建工具。只有提供审批回调时才注册 `run_tests`。 |
| 50 | [runner.py (line 184)](coding_agent/runner.py#L184) | `run()` → `agent_loop()`。传入同一个 Context、同一个 Compactor 和本轮注册表。传给 `model` 的函数是 `self._request_model`。 |

在 Loop 里看到 `await model(...)` 时，沿着 [Runner 的模型回调](coding_agent/runner.py#L84) 继续读。摘要和主请求都走这个回调。

<a id="request"></a>

## 8. AgentLoop 追加消息并准备主请求

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 51 | [loop.py (line 15)](agent_core/loop.py#L15) | 进入 `agent_loop()`。这里的 `turn` 循环变量是工具轮次序号，和会话层的 `_Turn` 含义不同。 |
| 52 | [loop.py (line 31)](agent_core/loop.py#L31) | 把 `{"role": "user", "content": prompt}` 追加到原始消息。此行在循环外，每次提交只执行一次。 |
| 53 | [registry.py (line 18)](agent_core/tools/registry.py#L18) | `registry.tool_schemas()` → 各工具的 `params_model.model_json_schema()`，生成本轮模型可见的工具定义。 |
| 54 | [loop.py (line 35)](agent_core/loop.py#L35) | 进入 `range(max_rounds + 1)`。默认最多执行 40 轮工具，最后还允许模型读取结果并给出回答。 |
| 55 | [loop.py (line 38)](agent_core/loop.py#L38) | 每次主请求前，`agent_loop()` → `compactor.prepare_request(context, tools, model, cancel_event, log)`。 |
| 56 | [compactor.py (line 134)](agent_core/compactor.py#L134) | `prepare_request()` → `micro_compact(context)` → `context.request_messages()`，先组装一份临时请求。 |
| 57 | [context.py (line 13)](agent_core/context.py#L13) | [`Context`](agent_core/context.py#L7) 的 `request_messages()` 把系统提示放在最前面。没有摘要时直接接上全部原始消息。 |
| 58 | [context.py (line 21)](agent_core/context.py#L21) | 有摘要时插入标明“仅供参考”的历史摘要。若当前用户指令已被覆盖，补回指令原文，再拼接 `messages[compacted_until:]`。 |
| 59 | [compactor.py (line 47)](agent_core/compactor.py#L47) | 回到 `micro_compact()`，倒序保留最近两批工具结果，更早的长结果在请求副本中缩到 512 字符以内。原始消息保持完整。 |
| 60 | [compactor.py (line 36)](agent_core/compactor.py#L36) | `estimate_tokens(messages, tools)` 把请求和工具定义序列化，按 UTF-8 字节数除以 3 向上取整。 |
| 61 | [compactor.py (line 140)](agent_core/compactor.py#L140) | 读取并清除 `requested`。未登记压缩且估算量低于输入预算的 80% 时，直接进入[主模型请求](#model)。否则选取摘要边界。 |

按 [模型配置](llm/deepseek.py#L12) 和 [Runner 的预算](coding_agent/runner.py#L62)，输入预算为 `1,000,000 − 32,000 = 968,000`，自动压缩阈值为 `774,400`。这个估算包含系统提示、已有摘要、可见消息和工具定义。

<a id="compact"></a>

## 9. 按预算或工具请求生成摘要（条件分支）

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 62 | [compactor.py (line 57)](agent_core/compactor.py#L57) | `prepare_request()` → `_boundary()`，从原始消息末尾向前查找保留起点 `end`。长任务中保住最近两批工具，空间允许时还会保留上一轮完整问答。 |
| 63 | [compactor.py (line 146)](agent_core/compactor.py#L146) | 若 `end` 没超过旧边界和本轮上次失败的边界，调用 `_retain_history()`，避免在相同范围重复请求摘要。 |
| 64 | [compactor.py (line 109)](agent_core/compactor.py#L109) | `_summarize()` 从 `start = context.compacted_until` 和旧摘要开始，仅处理原始区间 `[start, end)`。 |
| 65 | [compactor.py (line 85)](agent_core/compactor.py#L85) | `_summary_batch()` 用摘要专用提示词、上一份摘要和新增原文组装请求。每段按预算切分，同一条助手调用及其工具结果整组保留。 |
| 66 | [compactor.py (line 118)](agent_core/compactor.py#L118) | `model(request, [])` → `AgentRunner._request_model()` → 默认模型 `complete()`。传入空工具列表，适配层省略工具定义。 |
| 67 | [compactor.py (line 120)](agent_core/compactor.py#L120) | 校验摘要回复为非空助手文本且不带工具调用。有剩余分段时，把本段摘要带入下次 `_summary_batch()`，直到所有分段完成。 |
| 68 | [compactor.py (line 156)](agent_core/compactor.py#L156) | `replace(context, summary=summary, compacted_until=end)` 生成候选上下文，共用原始消息列表。此时旧 Context 还没被更新。 |
| 69 | [compactor.py (line 157)](agent_core/compactor.py#L157) | 对候选再做 `micro_compact()` 和 `estimate_tokens()`。只有新请求更短且不超预算，才采用候选。 |
| 70 | [compactor.py (line 164)](agent_core/compactor.py#L164) | 最后检查取消信号，再一起更新内存中的 `context.summary` 和 `context.compacted_until`，将压缩后的请求返回 Loop。 |

**回退分支**　[`_retain_history()`](agent_core/compactor.py#L127) 保留原请求。生成摘要遇到 `RunError` 或候选未通过时，会记下本轮的失败边界。若原请求也超过预算，则抛出 `RunError`。成功采用的摘要要等到[本轮收尾](#save)才有机会写入会话。

<a id="model"></a>

## 10. 主请求进入模型，返回助手消息

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 71 | [loop.py (line 44)](agent_core/loop.py#L44) | `agent_loop()` → `await model(messages, tools)`。这里使用刚才准备好的请求副本和完整的工具定义。 |
| 72 | [runner.py (line 84)](coding_agent/runner.py#L84) | `AgentRunner._request_model()` → `asyncio.create_task(self._model(messages, tools))`。持有当前请求，等待结束后在 `finally` 中清空引用。 |
| 73 | [deepseek.py (line 18)](llm/deepseek.py#L18) | 默认模型函数 `complete()` 读取运行环境配置，创建异步客户端。注入离线模型时由测试函数接管这一步。 |
| 74 | [deepseek.py (line 25)](llm/deepseek.py#L25) | `client.chat.completions.create()` 发出请求。主请求传工具定义，摘要请求使用 `tools or omit` 省略该字段。 |
| 75 | [deepseek.py (line 45)](llm/deepseek.py#L45) | `complete()` 检查结束原因，保留 `role`、`content` 与 `tool_calls`，沿 `_request_model()` 返回调用方。 |
| 76 | [loop.py (line 46)](agent_core/loop.py#L46) | 主请求返回后先检查取消，再把助手原始响应追加到 `context.messages`。摘要请求则回到 `_summarize()`，摘要文本不追加进原始消息。 |
| 77 | [loop.py (line 49)](agent_core/loop.py#L49) | 没有工具调用时校验回答并[结束运行](#outcome)。有工具调用且轮次未耗尽时继续下表。最后一次请求仍要求工具则报轮次超限。 |

<a id="tools"></a>

## 11. 依次执行工具，再回到主循环

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 78 | [loop.py (line 56)](agent_core/loop.py#L56) | `agent_loop()` 逐个检查取消信号，然后 `await invoke_tool(tool_call, registry, log)`。 |
| 79 | [invocation.py (line 30)](agent_core/tools/invocation.py#L30) | `invoke_tool()` → [`registry.get(name)`](agent_core/tools/registry.py#L15)，从本次注册表查找工具，保留 `tool_call["id"]`。 |
| 80 | [invocation.py (line 14)](agent_core/tools/invocation.py#L14) | `_validate_arguments()` → `json.loads()` → 检查对象类型 → `params_model.model_validate()`。校验失败时跳过执行。 |
| 81 | [invocation.py (line 44)](agent_core/tools/invocation.py#L44) | `await tool.invoke(params)` 按实际工具实例分派。文件工具走下面的工作区分支，`compact` 走压缩登记分支。 |
| 82 | [base.py (line 27)](coding_agent/tools/base.py#L27) | **工作区工具**　`WorkspaceTool.invoke()` 检查取消，调用具体工具的 `execute()`，通过可选的 `on_tool` 返回通知。需要审批时见[第 109 步](#stop)。 |
| 83 | [list_dir.py (line 22)](coding_agent/tools/builtin/list_dir.py#L22) | 以 `list_dir` 为例，`ListDirTool.execute()` → `asyncio.to_thread(self._list_entries, params)` → `resolve_path()` → `Scan.paths()` / `collect()`。 |
| 84 | [compact.py (line 17)](coding_agent/tools/builtin/compact.py#L17) | **压缩工具**　`CompactTool.invoke()` → `self.compactor.request_compaction()`，随后返回登记回执。该调用不发出模型请求。 |
| 85 | [compactor.py (line 30)](agent_core/compactor.py#L30) | `request_compaction()` 置 `requested = True` 并增加 `request_count`。同一批可登记多次，下一次 `prepare_request()` 消费一次标记。 |
| 86 | [invocation.py (line 50)](agent_core/tools/invocation.py#L50) | 两条分支在 `invoke_tool()` 汇合。成功输出或可预期的工具错误都包装为带原 `tool_call_id` 的 `tool` 消息。 |
| 87 | [loop.py (line 59)](agent_core/loop.py#L59) | `context.messages.append(tool_result)` 后才检查取消。若本批还有工具，回到第 78 步。整批完成后回到 [loop.py 第 35 行](agent_core/loop.py#L35)，再次准备主请求。 |

**同一批出现 `compact → list_dir → compact` 时**，Loop 先保存一条包含三个调用的助手消息，再按顺序保存三条结果。下一次进入 `prepare_request()` 时，`request_count == 2`、`requested == True`。这批只触发一次压缩尝试，长历史可能需要多段摘要请求。

<a id="outcome"></a>

## 12. 返回 RunOutcome，退出本轮 Agent 循环

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 88 | [loop.py (line 52)](agent_core/loop.py#L52) | `agent_loop()` 返回最终回答。此时完整的本轮原始消息已经追加到 `turn.context.messages`。 |
| 89 | [runner.py (line 188)](coding_agent/runner.py#L188) | 成功时 `AgentRunner.run()` 创建 `RunOutcome`，带回运行编号、状态、回答和手动压缩登记次数。 |
| 90 | [runner.py (line 133)](coding_agent/runner.py#L133) | 异常分支由 `_failure()` 生成 `failed` 或 `cancelled` 结果。外层协程直接取消时还会继续传播取消异常。 |
| 91 | [runner.py (line 196)](coding_agent/runner.py#L196) | `run()` 清理本轮取消信号引用，调用 [`finish_trace()`](coding_agent/tracing.py#L101) 并记录耗时。正常返回沿 `_run_turn()` 回到 `send_message()`。 |

Runner 的结果描述任务执行情况。会话层随后还要处理原始消息追加和元数据更新，二者都可能影响最终返回给宿主的提示。

<a id="save"></a>

## 13. 先追加原始记录，再提交摘要

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 92 | [manager.py (line 157)](coding_agent/session/manager.py#L157) | `send_message()` → `_finish_turn(turn, outcome)`。此时 `turn.context` 可能已经采用新摘要，`turn.session` 仍持有旧版本。 |
| 93 | [manager.py (line 186)](coding_agent/session/manager.py#L186) | `_finish_turn()` 检查 `turn.run_id`。Runner 忙而未接纳的请求没有本轮编号，不追加虚假的运行记录。 |
| 94 | [manager.py (line 200)](coding_agent/session/manager.py#L200) | `_save_run()` 先求值 `turn.record(outcome)`，再将生成的记录交给 `asyncio.to_thread(store.append_run, ...)`。 |
| 95 | [manager.py (line 49)](coding_agent/session/manager.py#L49) | `_Turn.record()` 取 `context.messages[history_length:]`，只保存本轮增量。首次模型请求前就中止时，至少保留用户提问。 |
| 96 | [model.py (line 58)](coding_agent/session/model.py#L58) | `SessionRun(run_id=..., status=..., messages=...)` 将编号和状态放在消息列表外。列表保留原始的助手调用及工具结果。 |
| 97 | [store.py (line 135)](coding_agent/session/store.py#L135) | `SessionStore.append_run()` → `read_meta()` → `_path()` → `run.model_dump_json()`。校验归属并处理上次未写完的尾行。 |
| 98 | [store.py (line 154)](coding_agent/session/store.py#L154) | 把本轮完整记录追加到 `thread.jsonl`。文件关闭且追加成功后，`_save_run()` 返回 `saved = True`。 |
| 99 | [model.py (line 40)](coding_agent/session/model.py#L40) | `_finish_turn()` 在 `finally` 调用 `Session.finish()`，把状态恢复为 `waiting_for_input`，更新会话时间。 |
| 100 | [manager.py (line 196)](coding_agent/session/manager.py#L196) | 判断 `saved`、`outcome.status == "success"`、`turn.summary_changed()`。三者同时满足才将 `turn.context` 作为候选传下去。 |
| 101 | [manager.py (line 55)](coding_agent/session/manager.py#L55) | `_Turn.summary_changed()` 比较 Context 与 Session 中的 `summary` 和 `compacted_until`。若都相同，沿用已有摘要字段。 |
| 102 | [manager.py (line 214)](coding_agent/session/manager.py#L214) | `_update_meta()` → `store.write_meta(session, candidate)`。没有候选时仍保存运行状态、时间和编号。 |
| 103 | [store.py (line 58)](coding_agent/session/store.py#L58) | 有候选时取新摘要和边界，用 `_summary_digest()` 计算所覆盖原文与摘要的校验值。将更新后的元数据写入同目录临时文件。 |
| 104 | [store.py (line 70)](coding_agent/session/store.py#L70) | `temporary.replace(path)` 原子替换 `meta.json`。替换成功后，才把新摘要、边界和校验值同步到内存中的 Session。 |
| 105 | [manager.py (line 84)](coding_agent/session/manager.py#L84) | `_operation()` 的 `finally` 清除独占状态和取消信号引用。宿主拿到最终结果，下一次提交回到[第 24 步](#send)。 |

每个会话位于 `.easycode/sessions/<会话编号>/`。`thread.jsonl` 按运行追加原始消息，`meta.json` 保存状态、索引和摘要。启动一轮时写入的 `active` 标记不会提前提交本轮摘要。

<a id="queries"></a>

## 14. 提交后的用量查询与原始历史（按需查看）

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 106 | [manager.py (line 131)](coding_agent/session/manager.py#L131) | `get_usage()` → `_read_history(current)` → `store.read_context()`。返回本次保存后可用的会话估算和有效摘要覆盖数。 |
| 107 | [manager.py (line 98)](coding_agent/session/manager.py#L98) | `micro_compact(context)` → `estimate_tokens(visible, [])`。这里没有系统提示词和工具定义，不请求模型，与第 60 步的运行预算口径不同。 |
| 108 | [manager.py (line 124)](coding_agent/session/manager.py#L124) | `get_history()` → `store.read_messages(current.id)`。直接返回可回放的原始消息，保留工具正文，不插入摘要或系统提示。 |

<a id="stop"></a>

## 15. 审批、取消与异常收尾（按发生位置查）

以下是独立分支，按触发条件阅读。

| 顺序 | 文件及行号 | 函数调用及作用 |
| ---: | --- | --- |
| 109 | [approval.py (line 16)](coding_agent/tools/approval.py#L16) | **审批**　[编辑](coding_agent/tools/builtin/edit_file.py#L26)和[新建](coding_agent/tools/builtin/write_file.py#L25)在未开启直写时、[测试](coding_agent/tools/builtin/run_tests.py#L45)在每次执行前，都会调用 `confirm()`。`await approve(preview)` 前后都检查取消，只有明确返回 `True` 才允许执行。 |
| 110 | [manager.py (line 139)](coding_agent/session/manager.py#L139) | **请求取消**　`SessionManager.cancel()` 先调用 `runner.cancel()`，再设置本轮共享信号，兼顾未进入 Runner 的等待。 |
| 111 | [runner.py (line 76)](coding_agent/runner.py#L76) | **等待模型**　`AgentRunner.cancel()` 设置共享信号并取消当前 `_request`。主模型和摘要模型都通过第 72 步创建这个 Task。 |
| 112 | [run_tests.py (line 84)](coding_agent/tools/builtin/run_tests.py#L84) | **测试进程运行中**　`RunTestsTool.execute()` 在 `finally` 中按需终止进程，限时等待读取任务并 `await process.wait()`。取消时返回的工具错误同样会被回填。 |
| 113 | [loop.py (line 59)](agent_core/loop.py#L59) | **工具已完成**　先记下真实结果，再由 `check_cancelled()` 阻止下一步。已完成的文件操作不会撤销。 |
| 114 | [manager.py (line 35)](coding_agent/session/manager.py#L35) | **读取历史失败**　`_Turn.interrupted()` 为尚未取得编号的提交单独登记编号，返回失败结果，避免带着空历史继续请求模型。 |
| 115 | [manager.py (line 153)](coding_agent/session/manager.py#L153) | **外层协程取消**　若 `_run_turn()` 抛出 `asyncio.CancelledError`，`send_message()` 先等待 `_finish_turn()`，随后重新抛出取消异常。 |
| 116 | [manager.py (line 205)](coding_agent/session/manager.py#L205) | **追加原始记录失败**　`_save_run()` 返回 `saved = False`。本轮不提交候选摘要，也不自动重试可能有副作用的工具。 |
| 117 | [manager.py (line 218)](coding_agent/session/manager.py#L218) | **追加成功但元数据更新失败**　保留运行结果并附加重载提示。若磁盘上仍是 `active`，下次恢复按第 20 步重建运行编号。 |

<a id="example"></a>

## 16. 对照三轮离线用例打断点

以下用例来自本地测试目录，公开仓库未跟踪 `tests/`。可以直接按表中数据核对源码。有本地测试时，打开 `tests/test_compactor.py` 第 180 行的 `test_manual_compact_after_batch_restart_and_repeat()`。用例从会话层开始，使用临时目录和假模型。它通过重新构造 Manager 模拟重启，适合观察同一份原文如何先后参与两次摘要。

| 场景 | 进入本轮时的原始条数 | 本轮追加 | 累计原始条数 | 已提交的 `compacted_until` |
| --- | ---: | ---: | ---: | ---: |
| 第一问（第 186 行） | 0 | 2 | 2 | 0 |
| 第二问，执行三个工具（第 196 行） | 2 | 6 | 8 | 2 |
| 重建 Manager 并恢复（第 209 行） | 8 | 0 | 8 | 2 |
| 第三问，合并摘要（第 210 行） | 8 | 4 | 12 | 8 |

**第二问为何增加 6 条？** 一条用户提问、一条含三个调用的助手消息、三条带各自编号的工具结果、一条最终回答。摘要请求和摘要正文都不会占用原始消息的位置。

**第三问为何只总结 6 条新增历史？** 第一份摘要已覆盖 `messages[:2]`。本次带上第一份摘要，再总结 `messages[2:8]`。新摘要覆盖前 8 条，完整历史仍有 12 条。对应断言见 同文件第 211–220 行。

| 断点 | 观察表达式 | 在第二问中应该看到什么 |
| --- | --- | --- |
| [manager.py 第 182 行](coding_agent/session/manager.py#L182) | `turn.history_length` | 进入 Runner 前是 2。 |
| [loop.py 第 38 行](agent_core/loop.py#L38) | `compactor.requested`、`compactor.request_count` | 本批工具全部回填后再次停在这里，分别为 `True` 和 `2`。 |
| [compactor.py 第 118 行](agent_core/compactor.py#L118) | `request`、`end` | 第一次摘要处理区间 `[0, 2)`，调用模型时传空工具列表。 |
| [manager.py 第 198 行](coding_agent/session/manager.py#L198) | `saved`、`turn.session.compacted_until`、`turn.context.compacted_until` | 依次是 `True`、`0`、`2`。原文已追加，新摘要还未写入元数据。 |
| [store.py 第 70 行](coding_agent/session/store.py#L70) | `updates`、`session.compacted_until` | 在带摘要的那次写入停下。单步执行替换和字段同步，Session 边界才变为 2。 |

还可以对照 分段摘要中途失败（`test_compactor.py:235`）、未提交的摘要保留旧版本（`test_compactor.py:302`）、写入完成后立即取消（`test_session.py:186`） 和 元数据更新失败后的恢复（`test_session.py:352`）。
