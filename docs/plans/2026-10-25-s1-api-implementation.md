# S1 API 完整任务链实施计划与验收标准

> 执行交接：本页供后续获准的实现者逐项执行，使用 subagent-driven-development 或 executing-plans，并遵守项目单写者和独立评审规则。**本轮只制定计划；用户明确要求暂时不改代码。本页的勾选项均未执行。**

> 2026-10-26授权更新：作者已要求实际实现下述“场景测试优先切片”，并以20条合成样本的真实T3及待作者五档评分表作为下一质量结果。已开发专用可信新库DraftLab、共享起草HTTP链及TS runner；实际进度和失败只记[重整计划§14](2026-10-25-project-reset-plan.md#14-p1-优先与端点依据2026-10-26)。上句“暂不改代码”是原计划阶段记录，不再阻止本切片实施。原V1/V2 agent主体/UI授予协议及A01–A24全套仍是后续设计，不能因lab场景成功勾选；Memory扩展等作者评分后再排序。

> 2026-11-06（D131）：按 D124，作者评分不再是 Memory 等后续增量的前置；先后顺序只以[长计划](2026-10-28-long-run-development-plan.md)为准。

**日期：**2026-10-25（America/Los_Angeles）。

**目标：**在隔离合成环境中，让一个外部调用方经真实 HTTP 完成 S1 的发起、选材、意图、准备、可信用户批准、一次执行、结果回读或取消，并让桌面和内置统筹入口复用同一套能力与状态。

**架构：**沿用 `soul-types → soul-runtime → soulcore` 的共同边界，HTTP、Tauri IPC、内置统筹适配器只负责传输或调度。任务 owner、准备、批准和物理工作结算由一个 Runtime 协调；模型只能提出类型化动作，不能取得原始 Session 或批准能力。

**技术栈：**Rust 1.83、现有 Axum/Tokio/serde/ts-rs/utoipa、Tauri、React/TypeScript、pnpm；复用两个现有 Cargo workspace 和锁文件，不预选新 agent 框架。

## 1. 授权、范围与完成层次

用户已同意 API 化及内外 agent 共用能力的方向，并要求制定具体计划和验收。本页细化的接口、状态与批准协议是**拟实施设计**，尚未修改产品行为或采纳为新 ADR。批准计划编写不等于批准代码实施、真实调用或研究恢复。

当前依据：[架构分析](../design/2026-10-25-backend-api-agent-analysis.md)、[ADR-002](../decisions/ADR-002-local-api-runtime.md)、[ADR-004](../decisions/ADR-004-s1-reply-development.md)、[长期战略](2026-10-23-long-term-strategy.md)、[S1 回复计划](2026-10-24-s1-reply-development.md)。开工版本为 `codex/soul-review-20261024` / `300ad958aa5b512fe70cb897b4db49310e15cb8d` 加已有未提交修改。当前 R4 已出现新的 C0/C1 与依据风险观察；本计划不覆盖或关闭其质量问题，最新事实仍见 [STATUS](../STATUS.md)。

首期包含：有来源的一对一连续片段、显式回复意图、T1 本地模板与 T2/T3 的 E1 工程链、可信本机确认、外部驱动及内置统筹适配器、桌面同步、拒绝/取消/断连/回读。T3 合成传输验收使用本机 fake 模型响应。

首期不包含：粘贴/Memory/Insight 全量 HTTP 镜像、自由检索整个日常库、agent 配置端点/密钥/采集/研究/遗忘、自动发消息、文件写执行、独立 daemon、MCP 平台选型、多 agent 平台、跨重启恢复草稿正文或自动重放批准。既有相关入口继续回归，不能因本片抽取而损坏。

| 完成层次 | 达成条件 | 不能据此宣称 |
| --- | --- | --- |
| V1 工程任务链 | 本页 A01–A24 在同一集成候选上有对应证据；包含真实 HTTP、真实注册 IPC、真实 Runtime/Session、fake 模型响应 | 真实模型理解意图、Windows 原生体验通过 |
| V2 调用方复用 | 外部 HTTP 驱动与内置统筹适配器通过同一能力场景集；状态、拒绝、来源和副作用一致 | 模拟 planner 是实际自主 agent；任意 agent 产品已兼容 |
| V3 实际 agent 使用 | 后续选定外部客户端和内部 planner，分别用合成任务完成真实工具调用；记录模型、请求、成本、失败与人工介入 | 本轮已获得模型预算、已完成质量或作者验收 |

本计划的近期实现范围是 V1/V2；V3 单列接入验收，不以脚本替代。V1–V3是本页证据层次，不是既有E1出网模式。实际代码开工前应将采用的主体/批准协议写入既有 API 决定的增量说明；只记录当时真正获准的范围，不预写本轮已批准。

## 场景测试优先切片（2026-10-25调整）

作者要求用HTTP场景减少重复编译和多层同义证明。近期使用结果是一个TS或Python scenario runner完成新隔离库→导入→设置档案语气→选消息→普通起草prepare/generate→取消或确认；确认不发送回复。复用已构建服务后改脚本不等Rust编译，后端改动仍须编译及必要回归。当前只是更新计划，既有“暂不改代码”保持；下表路由与runner未实现，不预写测试通过。

| runner需要的能力 | 当前缺口及拟补范围 |
| --- | --- |
| 建库、导入与档案设置 | 复用可信合成启动/生产导入，补测试所需的档案与语气设置通道；不让agent取得初始化或任意改档案权限 |
| 普通起草prepare/generate | 现有HTTP未等价覆盖普通起草，拟复用Session与Runtime owner、完整预览、可信批准、单次消费和取消/结果结算；不能用窄验证入口冒称已经覆盖 |
| Memory选材参与起草 | 补显式选材路径，不是全库自动召回；沿用来源、用途、预览、遗忘与旧准备失效语义 |
| 同一runner的两种数据模式 | 默认临时合成库和本机fake模型；获准独立库必须显式选路径和范围，不打开日常库、不自动外发，真实T3另按具体预算和材料许可执行 |

本切片补充原第1节“首期不含粘贴/Memory/Insight全量HTTP镜像”的规划：为场景补**最小普通起草与Memory选材能力**，不扩成全量镜像或自由检索。档案设置与普通起草/Memory接口的具体设计、可信调用方和实施责任待认领时明确，不伪造现有路由；这些测试能力不能自动注册到第4节受限agent工具或复用agent凭据。保留共同Runtime及可信批准方案，先围绕这条场景收敛，不要求为了跑测试先完成整个agent平台；P1–P5中的其余接入工作仍属后续规划。

四层方法以[S1调整](2026-10-24-s1-reply-development.md#2026-10-25进度与测试方式调整)为准。A01–A24保留为已规划的风险覆盖清单，不强制每项同时提供crate/Session/IPC/HTTP四份证据；同一生产路径的场景结果可复用，身份、传输、在途取消和授权边界有独有风险时补定向反例。第8节Q1–Q8按改动面选择，完整检查仅在可集成候选串行安排，不能把所有命令设为每次脚本改动的闭环。

**本次效率落地顺序：**先复用已有T3/单条本机评阅链取得可展示、可轻量评分的结果，再按重复劳动补最小批次执行/回读、隔离初始化、普通起草与Memory选材；外部/内置agent接入放在实际需要时。此顺序不自动批准本页完整产品API编码；当前已授权的展示/反馈脚本开发在S1计划认领，不等待P1–P5全套完成。旧包内“运行Q1/Q2”等要求按改动面裁剪，已有同候选同覆盖证据直接引用，不为每个包重复根/桌面完整检查或每条A项单独建文档。

## 2. 共同约束

- 一对一片段含待回消息最多 **10 条、4000 Unicode 字符**；不静默截断。使用生产导入索引核验同一会话、顺序和 Owner/ThirdParty 归属，不接收客户端伪造正文。
- 意图沿用 `accept/decline/defer/answer_only/custom`，缺省 `answer_only`，备注去首尾空白后最多 **60 Unicode 字符**，custom 非空。T1 当前片段接口不传 intent；首期只报告本地语气模板，不新增 T1 内容/立场语义。
- E1 保留完整预览、第三人默认占位、T3 原文二次确认、准确 origin、redactor、单次 capability 和现有请求一致性校验。模型/密钥/origin/超时成功变化按原语义失效准备；保存失败不伪造配置变化。
- 本机选材和本机结果展示不授权把正文送进外部 agent 的模型。默认 agent 返回值无姓名、账号、会话标题、消息/草稿正文、API Key、原始异常或本机路径。
- 所有出站模型请求走现有 `soul-egress`；一次 S1 批准不覆盖 planner 的多轮请求。已有真实材料许可保留原范围，不因本计划扩大或要求重复索取。
- 同库唯一 Runtime/Session owner；保留 canonical-path lease。既有 `active_draft`/DraftLease 容量同时服务其他后台工作，不为 agent 新开 Session 或平行模型槽。
- 长工作采用锁内 begin、锁外 execute、锁内 complete。锁顺序沿用 Session → control；事件通知不得持有 Session guard。
- 不新增数据库 schema、持久草稿/工具正文日志、hash、冻结 contract 或常驻流程账本。复用既有准备 ID、版本、一次消费及普通 UUID；生成 TS/OpenAPI 继续作为普通可重复输出检查。
- 全部工程开发先使用合成 fixture 和临时库；常规 synthetic host 的外部模型禁用保持。构建由主线程串行安排；不自动安装依赖、改锁、提交、推送或发布。

## 3. 首条完整使用流程

1. **可信启动完成初始化。** 创建新隔离库，使用生产导入流程载入一对一合成 fixture，显式设置合成档案语气。HTTP readiness 只显示可用布尔值及拒绝码；缺档案/来源时返回 `setup_required`，agent 不得自行改用户配置。
2. **agent 发起任务。** 发送模式与意图，取得 task 引用；来源未选时进入 `awaiting_source`。外部驱动和内置统筹调用相同的 `create_task`。
3. **用户在本机选定来源范围。** Soul 展示本机联系人、时间线与正文，用户选定待回消息及可用上下文范围；trusted UI 把范围绑定到该任务。agent 仅取得任务内的临时引用、方向、可用性、顺序和条数，不得到原始 source UUID/账号/绝对时间。
4. **agent 选择允许的连续片段。** 可以提出前置条数，核心在已选范围中核验并生成 selection；越范围拒绝。看不到正文的 agent 不负责语义挑选；需要语义判断时交给本机用户，或未来单独获准的模型投影。
5. **准备一次回复。** T1 生成本地模板；T2 准备占位请求；T3 先请求本机原文授权，再准备包含获准原文的准确请求。用户意图、来源和模式均绑定当前 task revision。
6. **用户批准准确请求。** UI 读取 Runtime 持有的完整准备，展示 actual origin/model、全部脱敏材料、意图和请求边界；T3 保留原文确认步骤。可信批准入口把一次执行权授给任务原 owner。
7. **原 agent 请求执行。** 仅发送 task/revision/request_id，不提交正文、plan_hash 或 `approved=true`。Runtime 验证 owner、UI 授权、来源、配置和有效期后，一次消费并启动生产工作。
8. **回读结果或取消。** 草稿由本机 UI 展示；agent 取得 `actual_source`、降级原因、状态及本机结果引用。来源失效或取消后不交付晚到正文。HTTP 断连后继续按 task/request_id 回读，不重复生成。

这是一条包含人工选材/批准节点的完整 API 使用链；不宣称无人值守。后续若允许特定模型读取正文，需要新增明确的数据投影和接收方规则，不能由“接入 agent”推导。

## 4. 能力接口与调用方分工

### 4.1 类型与共同入口

新增边界类型集中于计划文件 `crates/soul-types/src/s1.rs`。以下是精确的设计名称，尚不是已有源码；实际内部命名可在实施时保持一致地调整，不形成冻结 contract。

| 类型 | 字段与约束 |
| --- | --- |
| `S1Mutation<T>` | `epoch: string`、`request_id: UUID`、`expected_revision: u64/null`、`input: T`；创建时revision为null，其余写入必须匹配 |
| `S1CreateInput` | `requested_mode: T1/T2/T3`、`intent: ReplyIntent`；不接收caller、库路径、端点或正文 |
| `S1SelectInput` | `source_ref: string`、`preceding: 0..9`；source_ref是可信UI已绑定到该task的目标引用，preceding不得越用户选定范围 |
| `S1ReviseInput` | 完整的新 `requested_mode` 与 `intent`；成功时revision递增，旧准备/批准/结果引用失效 |
| `S1TaskView` | `epoch/task_id/revision/state/requested_mode/actual_source/fallback_reason/selection_count/physical_running/result_ref/reason_code`；尚未产生的观测为null，不填零或成功 |
| `S1RequestView` | `request_id/task_id/operation_id/state/reason_code`；只供同caller回读受理记录，不含请求正文 |
| `S1LocalPreview` | 准确请求材料、来源展示和配置；仅可信本机UI取得，禁止序列化到agent工具结果 |
| `S1LocalResult` | 草稿及来源回执；仅本机UI取用，由第5.4节新增的唯一内存结果槽持有，读取时重新核验来源与有效期；不持久化、无第二份服务端正文缓存 |

Runtime 提供一个 `S1Capabilities` 受限入口，公开动作是 `create_task / task / request_status / source_options / select_source / revise_task / prepare / execute / cancel`。可信本机入口另有 `bind_source / local_preview / confirm_original / approve / reject / local_result / revoke`，不得注册为 agent 工具。

实现时动作形状统一为 `S1Capabilities.action(context, task_id, S1Mutation<Input>) -> Result<S1TaskView, S1Error>`；创建无task_id，纯读取无Mutation，`source_options/request_status`返回各自有界投影。`context` 由可信宿主构造，不能反序列化自JSON。错误码复用现有拒绝原因并补明确安全映射，不将解释文本或状态码用于猜测业务结果。

### 4.2 HTTP 与内部映射

| HTTP 路由（拟新增） | 共同能力 | 允许调用方 |
| --- | --- | --- |
| `GET /v1/s1/capabilities` | epoch、支持模式、只含布尔值的readiness | 当前认证驱动 |
| `POST /v1/s1/tasks` | create_task | 外部驱动 / 内置统筹的等价函数调用 |
| `GET /v1/s1/tasks/{task_id}` | task | 原owner |
| `GET /v1/s1/requests/{request_id}` | request_status | 原owner，须匹配epoch |
| `GET /v1/s1/tasks/{task_id}/sources` | source_options | 原owner；仅该任务已由UI批准用于本机选择的范围投影 |
| `POST /v1/s1/tasks/{task_id}/selection` | select_source | 原owner |
| `PATCH /v1/s1/tasks/{task_id}` | revise_task | 原owner；在途只允许取消，不并行换输入 |
| `POST /v1/s1/tasks/{task_id}/prepare` | prepare | 原owner |
| `POST /v1/s1/tasks/{task_id}/execute` | execute | 原owner，E1必须另有可信UI许可 |
| `POST /v1/s1/tasks/{task_id}/cancel` | cancel | 原owner；可信UI revoke走独立入口 |

HTTP只读接口也检查owner。新agent凭据只获上表能力，不能因复用旧Bearer而获得既有Memory正文、修改、遗忘等路由。首期一个外部驱动身份、一个内置统筹身份和实际WebView身份足够；多外部agent独立凭据暂不承诺。同凭据多进程仍视为同一驱动。

`Caller`增加由宿主产生的内置统筹身份及角色判定；外部agent的认证映射与原legacy合成驱动分开。Tauri继续从实际WebView label建立身份。缺失、非法、过期认证在业务前拒绝；JSON中caller/role/批准字段作为未知字段拒绝。令牌只走现有受限交付通道，不进URL、参数或日志；当前用户ACL仍不宣称隔离同账户恶意进程。

### 4.3 外部与内置如何共用

| 调用方 | 持有的对象 | 能做什么 | 不持有什么 |
| --- | --- | --- | --- |
| 外部agent/脚本 | 受限HTTP凭据、TaskView、request_id | 选择允许动作，等待本机用户，回读/取消 | Session、数据库、UI凭据、模型密钥、未获准正文 |
| 内置统筹 | host注入的 `S1Capabilities` handle和内置Caller | 用同样DTO与拒绝码编排；首期实现固定S1工作流 | 原始Runtime/Session、批准组件、任意shell |
| 可信UI | 本机展示与批准接口 | 选来源、确认原文、批准/拒绝/撤销、看草稿 | 不把批准能力借给agent，不冒充任务owner |

首期外部驱动采用仓库内Node脚本，内置采用同进程Rust适配器与固定S1工作流；两者用于验证能力可复用。未来外部客户端可加MCP薄层，内部planner可把模型输出转换成同一组动作；这两层均不能直接调用业务内部方法。实际LLM自主规划与真实外部agent工具注册属于V3，证据不足时明确写“适配器已验，实际agent未验”。

## 5. 主体、批准与生命周期协议

### 5.1 批准不转移任务所有权

现有HTTP与UI Caller隔离不能靠“让UI冒充HTTP”绕开。任务和准备始终属于原agent。UI通过可信批准入口对Runtime持有的准确准备授权，内存许可绑定 `owner + task_id + revision + preparation_id + action + source/config binding + expiry`；expiry不超过既有核心准备有效期，批准不延长它。

agent只看到批准状态；它随后执行时，Runtime同时验证owner与该许可，在锁内一次消费后调用原 `begin_draft`。失败仍按原核心是否派发/消费的语义回执，不重造授权。现有plan_hash继续用于原请求匹配，不新增hash，也不把其回显作为用户批准证明。

T3分两步：agent请求原文模式仅进入 `awaiting_content_consent`；可信UI确认这次原文用途后才调用原 `prepare_conversation_draft(include_original=true)`；完整请求展示后再调用approve。T2无需原文同意，但仍需准确E1请求批准。修改模式、意图、选材或有效配置后，两类许可均失效。UI reject与revoke应记录明确状态而不消费其他owner准备。

### 5.2 单个活跃S1任务与状态

首期同一Runtime只接受一个活跃S1任务，任何入口的新S1任务都不能静默抢占已有桌面准备；返回 `busy`，由用户显式撤销后再开始。此规则是拟新增的跨入口协调规则，不重写其他现有业务槽语义；其他后台工作持有physical slot时同样拒绝生成。普通桌面路径也必须接入协调，不能留下第二条直接prepare路径。

准入必须双向发生在任何 `clear_segment / invalidate_drafts / take` 之前，owner核对与实际Session调用处于同一锁定区间。覆盖旧粘贴、Memory、Insight、片段的prepare/select，以及普通generate/discard和触及同一槽的后台工作；仅加事后事件或reconcile不足以防止先销毁再返回Busy。非owner或其他任务拒绝时，原selection/preparation/grant/physical slot均不变。用户明确接管走可信revoke，先让旧任务失效/结算后再创建新任务，普通旧prepare不隐式接管。来源遗忘、合法配置变更仍保留其既有失效权，不能被S1占用阻止合法遗忘。

```text
created → awaiting_source → selected
T1: selected → prepare → completed(template)
T2: selected → prepare → awaiting_approval → approved → running → completed
T3: selected → prepare → awaiting_content_consent
    → 本机确认原文并准备 → awaiting_approval → approved → running → completed
未派发: cancel/reject/expiry/source-invalid → cancelled/rejected/expired/invalidated
在途: cancel/source-invalid → cancelling或invalidated + physical_running=true
      → 真实worker结算 → 禁止旧结果交付，physical_running=false
```

`failed`表示已知失败；`unknown`表示当前没有可靠结算证据，不当作未执行。requested_mode与actual_source分别返回；请求T3后回退模板仍记actual_source=template，不能记内容理解成功。

选择、准备、意图变更、开始和结算进入既有无正文事件与快照。来源遗忘、档案/端点变更、其他准备链或后台失效继续触发核心revision核验和Runtime归属核对。UI在开始时禁止旧读取投递，结算后只重读，不自动重做prepare/approve/execute。

### 5.3 断连、重复请求、结果期限

- 调用方在请求前生成普通UUID `request_id`。Runtime在任何业务副作用前登记 `(caller, epoch, request_id)` 及类型化参数、task/operation引用。记录仍存在时，同键同参数返回原回执；不同参数返回冲突，不额外生成。直接比较类型化参数，无需请求hash；不承诺回执保留窗口外的永久幂等。
- 即使创建/execute响应丢失，调用方也可按已知request_id查询；不得仅在POST响应里发一个调用方事前不知道的operation_id作为唯一恢复办法。
- 一次prepare revision最多派发一次模型工作。重试不同request_id也不能绕过已消费状态；取消后晚到响应不复活任务。
- 首期控制记录仅保内存：一个活跃任务，最多32个终态任务元数据回执，每任务最多32个mutation去重记录，终态最多保留10分钟；这是有界资源初始值，不是效果阈值。未结算任务及其请求记录不得淘汰；容量不足明确拒绝新受理，保留可信UI撤销通道。当前准备沿用核心有效期，新增本机结果沿第5.4节处理，回执期限不延长正文或批准寿命。
- 回执过期或清除后返回 `receipt_unavailable`；epoch变化返回 `session_changed`。两者都不能证明未执行，不自动重新生成。旧task/许可不跨重启恢复。只有原业务已有持久结果时才允许明确回读，不新增持久草稿账本。
- 同epoch中未知的旧create POST无法仅凭UUID与首次请求区分：服务端可以按新请求创建**新task_id、awaiting_source**，不继承原来源、许可或结果；客户端在receipt_unavailable后禁止自动这样重发，应交给用户决定。旧execute的task/revision若不存在或已终结，始终拒绝，不因request_id未知而重建任务。保留中的任务即使请求记录不可用，也不能再次派发已消费revision。
- HTTP断连不取消worker；shutdown停接新任务后等待真实结算。无证据的等待超时保留unknown和owner，不伪造取消成功或释放容量。

### 5.4 本机结果的唯一内存持有者

现有 `draft_conversation_reply` 和 `complete_draft` 直接返回DraftValue，并无服务端普通草稿结果槽；T1还会在返回前清空selection、推进核心revision。因此P1必须新增 `S1LocalResultSlot`，由Runtime唯一持有正文；Session只提供来源/版本核验，不再保存另一份结果。它属于明确新增的短时内存结果生命周期，不是复用一个不存在的结果有效期。

结果槽绑定 `owner/task_id/task_revision/result_ref/actual_source`、最少的可复验来源引用、完成后的核心revision和 `expires_at`；正文不进入request回执、agent DTO、事件或日志。初始有效期为完成后5分钟，只能由可信UI读取；状态回执可以保留10分钟，但过期result_ref不可再读。

T1执行前在锁内取得来源绑定，执行后在同一锁定区间确认这是本任务的合法自结算并绑定**完成后的revision**；不能拿执行前已被T1失效的selection_id作为唯一结果读凭据。E1仅在原complete通过来源/工作归属/过期核验后发布槽。新增核心安全投影/核验方法应让Runtime按原来源引用复验，而不重新prepare、改变选材或绕过遗忘。

第一次及随后本机读取均重新验证task/owner、来源、revision和期限。取消/撤销、来源遗忘或变更、后续语气/有效端点/意图/片段变化、用户关闭结果、新任务开始和到期清除结果槽；本次T1合法自结算与后续外部失效必须能区分。桌面收到失效事件时也清除其显示副本；已交给系统剪贴板或用户另存的副本不承诺可撤回。结果已失效后，迟到的读取/worker completion不能重建槽。

## 6. 实施包、文件责任与交付顺序

每包开始先读当前相关diff并运行最小新增反例；首次失败、修复和复跑保留。文件路径下标“新增”为拟创建，目前不存在。共享授权与Session热点由同一Rust owner串行；UI写者只在DTO交接后并行。首次协调点约45分钟，回答当前问题后停止扩扫；构建资源失败无新假设时转做独立文档/UI工作，不无限重跑。

### P1：先完成无模型的S1完整链

**交付：**可信合成初始化 → HTTP创建 → 本机绑定来源 → 受限片段选择 → T1模板 → 本机结果/agent元数据；同进程内部适配器能调用同一入口。T1不声称按intent理解内容。

**文件：**新增 `crates/soul-types/src/s1.rs`、`crates/soul-runtime/src/s1.rs`、`crates/soul-runtime/src/s1_result.rs`、`crates/soul-api/src/s1.rs`；修改各自lib导出、`soul-runtime/src/ownership.rs`、`soul-api/src/transport.rs`/`writes.rs`/`openapi.rs`、`soulcore/src/commands/session.rs`/`session_segment.rs`、桌面`commands.rs`及注册点；新增合成fixture目录 `fixtures/s1-api/`。不直接公开原 `ConversationSummary.peer_label` 或 `ConversationSegmentView.messages`。

**测试文件：**新增 `crates/soul-runtime/tests/s1_tasks.rs`、`crates/soul-api/tests/s1_http.rs`；扩展 `crates/soul-types/tests/boundary.rs` 和桌面 `tests/ipc_roundtrip/conversation_segment.rs`。

**消费/产生：**复用 Session list/timeline/select/draft_conversation_reply、profile/set_voice；产生第4节DTO、受限Caller与TaskView、局部请求回读和S1事件。涉及普通draft/selection的pending metadata在Session中只投影ID/revision/可用性，不复制正文。

- [ ] 用三条以上同一一对一合成消息经生产导入建立来源；另备跨会话、不可读来源、10/11条与4000/4001字符反例。
- [ ] 先写 `http_task_to_local_template`、`agent_cannot_read_local_bodies`、`wrong_owner_cannot_select_or_cancel`，确认失败来自缺失能力而非fixture错误。
- [ ] 实现可信初始化、任务创建/来源绑定/片段/T1链、唯一内存结果槽和受限HTTP投影，接通实际Tauri命令；UI/HTTP/内部请求不得各自持有Session副本。
- [ ] 同步生成TS/OpenAPI，运行Q1与P1新增IPC定向用例；以A01–A05、A09、A18–A19、A24记录成功与拒绝。P1尚不声明E1链完成。

### P2：完成可信批准与E1链

**交付：**T2/T3准备 → 本机完整预览/必要原文确认 → 原owner执行 → 本机草稿和agent结果状态；生产prepare/begin/execute/complete全链经过Runtime。

**文件：**新增 `crates/soul-runtime/src/s1_approval.rs`；修改P1的runtime/types/API文件、`soulcore/src/commands/session.rs`/`session_segment.rs`/`session_endpoint.rs`及最少pending投影；桌面`commands.rs`/`lib.rs`/`core.ts`；新增 `apps/desktop/src/routes/DraftTaskReview.tsx` 并接入 `Draft.tsx`。原密钥/端点配置继续仅在可信Settings流程。

**测试文件：**新增 `crates/soul-runtime/tests/s1_approval.rs`、桌面 `tests/ipc_roundtrip/s1_api_task.rs`、`apps/desktop/src/routes/Draft.taskReview.test.tsx`；复用既有 `reply_intent_chains`、`conversation_segment`、`session_draft_work` 和 `endpoint_configuration` 反例。

**消费/产生：**消费P1 task/revision/owner和生产E1 plan；产生独立于agent的approve/reject/revoke入口、单次内存执行许可、无正文审批状态。内部批准入口绝不挂入公共HTTP/MCP工具表。

- [ ] 先写 `agent_cannot_self_approve`、`ui_grants_original_owner_without_impersonation`、`changed_intent_revokes_grant` 和 `preview_equals_dispatched_request`。
- [ ] 实现第5.1节授权协议；将相关IPC准备/生成/取消迁到Runtime，保持已有IPC参数兼容或同批更新唯一前端适配。旧粘贴/Memory/Insight/片段和discard必须在任何clear/invalidate/take之前做owner准入，不让旧命令绕过owner或先破坏状态再报告Busy。
- [ ] 实现T3两阶段本机确认，T2占位预览，T1模板标识；返回实际来源与降级，清除/遗忘使本机结果引用失效。
- [ ] 测试harness在新临时库和固定synthetic fixture上启动受控loopback fake模型；复用生产E1客户端记录实际请求次数/形状。默认synthetic入口与已有S1Validation白名单不放宽。
- [ ] 为跨crate联调新增默认关闭的 `s1-agent-lab` 测试feature和专用构造入口；其可信构造代码自行创建全新fixture Runtime并仅接受测试harness持有的准确loopback origin，不接HTTP提供的路径/端点/密钥，不进入默认生产构建。测试feature不提供真实数据载入入口。
- [ ] 执行Q1/Q2及A06–A12、A20；独立评审owner、批准、数据投影与默认feature构建边界后才记本包完成。

### P3：闭合跨入口失效、在途取消与重试

**交付：**三个入口共享生命周期；响应丢失可找回受理记录，取消/遗忘后的晚到结果不交付，后台slot未结算时不会被抢占。

**文件：**修改 `soul-runtime/src/s1.rs`/`ownership.rs`、API `s1.rs`/`transport.rs`、`soulcore/src/commands/session.rs` 的安全投影；桌面 `runtime_events.rs`、`core.ts`、`Draft.tsx`。审计/事务复用现有核心语义，不新增正文审计或数据库表。

**测试文件：**新增 `crates/soul-runtime/tests/s1_lifecycle.rs`，扩展 `soul-api/tests/s1_http.rs`、桌面`s1_api_task.rs`、`core.runtimeEvents.test.ts`、`routes/Runtime.refresh.test.tsx`和`Draft.taskReview.test.tsx`。

**消费/产生：**消费P1/P2状态和已有DraftLease；产生第5.2/5.3节的完整回读、busy、取消、epoch和快照失效语义。P1/P2已有最小重复请求拒绝，本包补足跨入口时序及容量/过期证据，不能在此前临时关闭安全检查。

- [ ] 用可控fake响应延迟制造“已发出但未返回”，同时从HTTP、注册IPC与内置入口请求第二次生成；断言请求总数及slot实际占用。
- [ ] 覆盖创建响应丢失、execute响应丢失、相同request_id改参数、不同request_id重放已消费revision、回执过期及epoch变化。
- [ ] 把所有影响本片的可信写入接入开始/结算通知与pending归属核对：片段/意图、普通draft/discard、profile语气、成功endpoint配置、来源遗忘/导入失效；列出接入表，并验证旧准备链及后台在触及槽之前的双向准入；合法遗忘和配置失效仍生效。
- [ ] 运行A13–A19、A21–A23原反例和相关既有回归；事件缺失/重连只导致重读，不重做生成。未解析的物理结算保留unknown，不以计时器释放。

### P4：证明外部驱动与内置统筹共用能力

**交付：**一份可重复的合成S1操作流程，外部Node驱动经HTTP、内置Rust统筹经受限handle运行同一套场景；本机UI负责同样的选材与批准节点。

**文件：**新增 `scripts/s1-api/client.mjs`、`scripts/s1-api/scenarios.mjs`、`scripts/s1-api/README.md`、`crates/soul-runtime/src/s1_orchestrator.rs`、`crates/soul-runtime/tests/s1_consumers.rs`；桌面注册内部统筹入口。脚本不引入依赖或shell执行工具。

**消费/产生：**消费相同DTO/拒绝码；外部驱动不能读Session/库，内部统筹构造函数只接 `S1Capabilities` handle，不接Runtime/Session/批准组件。产生 `NeedsUser / Wait / Done / Stopped` 编排结果。每次状态推进只调用一个已允许动作，read/poll不触发生成；不引入通用LLM循环。

- [ ] 编写共享场景描述：未选来源、T1完成、T3等待本机批准、被拒绝、取消、来源失效、降级、结果未知。比较业务投影，忽略随机ID和时间值；不增加冻结snapshot。
- [ ] 实现外部HTTP客户端与内部固定S1工作流，均在缺配置/权限时返回NeedsUser，不擅自修改配置或自批准。
- [ ] 编排设置可中止的调用/等待预算并在停止时查询真实物理状态；停止循环不宣称任务取消。预算由可信宿主提供，agent不能扩大；测试以小预算触发停止，不增加付费请求。
- [ ] 执行A22并记录两个消费者各自实际路径；文档明确“脚本与统筹适配器已验”以及V3真实agent尚未执行。
- [ ] 给V3留具体接入步骤：选择一个实际外部客户端注册上述工具；内部planner只能输出同样动作，由同一执行器核验；新增模型调用须另行明确端点/合成输入/预算及逐次批准规则，不能借用S1批准。

### P5：集成候选验收与交接

**交付：**同一候选上的完整合成链证据、独立评审、准确的未覆盖项，以及可供作者查看的本机批准/结果流程。

**文件：**更新本页执行回执、`docs/architecture/local-api.md`、生成的 `local-api.openapi.json`/`apps/desktop/src/generated/runtime.ts`、PLAN_INDEX和STATUS；独立评审放 `docs/reviews/2026-10-25-s1-api-plan.md`（本轮仅计划评审）及实施时实际日期的候选评审记录。

- [ ] 主线程将P1–P4集成到同一候选；按第8节串行运行受影响测试、两个workspace、前端和既有边界检查，保存各退出码及过滤项。
- [ ] 在同一Runtime的注册IPC测试应用中同时启动真实loopback API和内置适配器，运行A23；不能用三个各自通过的独立Session测试替代。
- [ ] 安排独立只读审查实际diff和证据；修复具体问题后复验原反例，不固定重复扫描轮次。
- [ ] 生成工程交接：已实现接口、真实HTTP/fake模型边界、已知失败/未知、作者需观察的原生批准/显示、V3与R4质量未验；不自动勾选G-M或关闭Goal。

## 7. 验收矩阵

所有用例默认合成来源/临时库。下表均为**未来验收标准，当前未执行**；“零请求”指fake端点实际观测计数，不能只断言客户端错误。测试名为计划名称。

| ID | 场景与触发 | 必须观察的结果 | 证据位置/阶段 |
| --- | --- | --- | --- |
| A01 | 新库未建profile/未导入；agent发起 | setup_required，明确缺项；不自动改档案/端点、不回退日常库 | runtime/API，P1 |
| A02 | 可信初始化后，HTTP创建→本机选源→片段→T1 | 草稿只在本机；actual_source=template；agent无正文；不是意图理解成功 | HTTP+注册IPC，P1 |
| A03 | 正常/跨会话/伪造ref；10/11条、4000/4001字符 | 正常连续片段可用；其余明确拒绝，不截断/不伪造来源 | core+runtime，P1 |
| A04 | 5种intent、默认、custom空、60/61 Unicode | 枚举/默认/边界准确；E1预览与wire含相同意图；T1限制明确 | core+API，P1/P2 |
| A05 | 外部agent访问旧Memory正文/遗忘路由；JSON自报caller/approve | 认证能力拒绝/未知字段拒绝，零业务副作用；响应/错误/事件无正文及密钥 | HTTP边界，P1 |
| A06 | 未UI批准而agent execute，或直接提交plan_hash/approved | 拒绝且fake请求0；合法UI批准授给原owner后可执行 | runtime+IPC，P2 |
| A07 | B读/改/取消/消费A任务；同token两个进程 | 不同主体拒绝且A不被消费；同token明确同一驱动，不虚称隔离 | 三入口，P2 |
| A08 | T2与T3各完成一次 | T2仍占位；T3有本机原文确认+完整预览；生产E1实际wire与批准请求一致，准确origin无重定向绕过 | HTTP→Soul→fake，P2 |
| A09 | 用户拒绝/撤销/准备到期后execute | 状态准确，零请求，不能自动刷新批准期限；其他任务不被误取消 | runtime+UI，P1/P2 |
| A10 | 批准后改intent/片段/模式/有效语气或成功改endpoint | 原准备和批准失效；新请求须重准备/确认；旧execute请求0 | core+三入口，P2 |
| A11 | endpoint验证或持久化失败 | 保留原有效配置及其原语义；无错误宣称切换/出网，凭据不回显 | 现有配置反例+runtime，P2 |
| A12 | prepare后遗忘；begin后execute前遗忘 | 拒绝派发，fake请求0，不退化为无来源粘贴 | core+集成，P2 |
| A13 | fake已收到后取消/遗忘/输入失效 | 已发生请求保留审计；晚到正文不可交付；未结算期间physical_running=true、第二次Busy | 延迟fake+三入口，P3 |
| A14 | 同prepare多入口并发execute、同/不同request_id重试 | 一次批准最多1次fake请求/worker；非owner拒绝；重复同请求回读不重跑 | 并发集成，P3 |
| A15 | 创建或execute响应被丢弃 | 原caller按事前request_id找到原task/operation；同ID变参数冲突；请求总数不增加 | HTTP断连，P3 |
| A16 | 同会话回执过期；旧GET/create/execute重发；host重启epoch变 | GET不可用不证明未执行；未知create至多新建awaiting_source且不继承权限；旧execute始终不能重派发；epoch变使旧批准无效，正文不恢复 | 生命周期，P3 |
| A17 | 取消发生在派发前/派发后；关服遇在途 | 分别零请求或等待结算；shutdown不丢worker；客户端timeout不是取消证明 | HTTP+worker，P3 |
| A18 | 外部开始时UI旧读取未返回；事件缺口/重复/重连 | 旧正文/预览不能覆盖；按快照重读；不自动prepare/approve/execute | frontend+IPC事件，P1/P3 |
| A19 | 双向占用：旧粘贴/Memory/Insight/片段/后台先占槽；或S1在selected/awaiting_approval/approved/running时旧IPC prepare/discard进入 | 前者新S1 Busy；后者在clear/invalidate/take前拒绝，原owner/selection/preparation/grant/slot不变且仍可继续/结算；明确可信接管和合法遗忘另验 | 现有核心回归+注册IPC三入口，P1–P3 |
| A20 | fake返回空/不可读/延迟/失败 | 按核心实际行为记录endpoint/template/none、降级/失败；unknown不填成功，模板不计T3理解 | E1集成，P2/P3 |
| A21 | 回执/请求容量满、错误鉴权/Host/Origin/超限输入 | 有界拒绝且不新派发；不淘汰未结算项；普通synthetic仍禁模型，默认构建无lab入口 | 默认/feature双构建，P3 |
| A22 | 相同场景分别由外部Node和内部适配器执行 | 同一DTO与拒绝/状态语义；无raw Session/批准绕行；预算停循环不伪称已取消 | consumers，P4 |
| A23 | 同一Runtime内真实HTTP、注册IPC、内部适配器完整串联 | 一份Session/owner、一次批准/派发、UI状态一致、断连/失效真实可回读；保存实际入口与候选 | 里程碑集成，P5 |
| A24 | T1合法自结算及E1完成后UI首次/再次异步读；随后过期/改输入/遗忘/新任务 | 正常result_ref可解引用；agent无正文；T1不因自身invalidate立即失效；后续失效清槽、旧引用拒绝，10分钟回执不延长5分钟正文，不被迟到响应恢复 | runtime结果槽+UI，P1/P2/P3 |

A01–A24覆盖工程行为，不给R4内容质量打分。V3另须记录实际外部agent与内部planner的工具轨迹、人工介入和失败；对模型遵从意图、事实依据、个人表达及编辑负担沿原R4/R6口径评价，不能用fake响应代签。

## 8. 验证命令与证据安排

本节命令是**后续实施时运行**，本轮没有执行。所有命令在 `pwsh` 中运行，脚本首行 `$ErrorActionPreference = 'Stop'`，每个原生命令立即检查 `$LASTEXITCODE`；日志显式UTF8写入实施时已确认的 `E:/SoulSyntheticLab/` 任务目录。新增test/feature只有实现后才存在，不能提前记通过。

| 编号 | 命令及覆盖 |
| --- | --- |
| Q1 | `cargo test -p soul-types -p soul-runtime -p soul-api --locked`；类型、owner、API默认路径和生成输出检查 |
| Q2 | `cargo test -p soulcore --test conversation_segment --test reply_intent_chains --test session_draft_work --test endpoint_configuration --locked`；已有核心来源/意图/物理工作与配置反例 |
| Q3 | `cargo test -p soul-api --features s1-agent-lab --test s1_http --locked`；新feature的真实HTTP/fake模型链；另保留Q1默认feature拒绝 |
| Q4 | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --all-targets --locked -- --skip windows::runs_on_windows --skip collection_can_be_granted_and_taken_back_over_the_ipc --skip a_restart_finds_collection_off_again`；独立桌面workspace过滤合成检查 |
| Q5 | `pnpm --filter @soul/desktop exec vitest run src/core.runtimeEvents.test.ts src/routes/Runtime.refresh.test.tsx src/routes/Draft.taskReview.test.tsx`；开发定向回归。集成候选运行原 `lint`、`test`、`build` |
| Q6 | `cargo test -p soul-policy -p soul-egress --locked`；`cargo run -q -p xtask --locked -- schema-freeze --check`；`cargo run -q -p xtask --locked -- e0-audit`；`cargo run -q -p xtask --locked -- denylist-audit` 分别运行并检查退出码；不新增冻结规则 |
| Q7 | `cargo fmt --all -- --check`；桌面另运行 `cargo fmt --manifest-path apps/desktop/src-tauri/Cargo.toml --all -- --check` |
| Q8 | `cargo test --workspace --locked -- --skip windows::runs_on_windows`；集成里程碑根workspace过滤合成回归，覆盖共享Session的跨模块影响；不等于完整G-W/G-L |

Q1/Q2及Q5定向命令用于开发切片；P5在同一候选串行安排Q8、Q3、Q4、前端全套、Q6边界检查与Q7。同候选/配置已被完整范围覆盖的局部测试复用证据，不机械再跑Q1/Q2或重复已被Q8覆盖的policy/egress测试。若桌面同Runtime集成依赖lab feature，桌面dev依赖显式启用该测试feature，普通生产依赖仍默认关闭，并核验默认/测试依赖图。根/桌面不是同一workspace；Q4三项、Q8一项过滤必须写入回执。打包和正式G-W/G-M、暂缓G-L不因本页自动启动或通过。

TS/OpenAPI需要变更时，使用现有 `cargo run -p soul-types --example typescript --locked` 和 `cargo run -p soul-api --example export_openapi --locked`，审核生成差异后再执行输出一致性测试。依赖未变不改两个锁文件；必须改依赖时先说明具体需要，不因`--locked`失败静默解锁。

每个A项回执最少包含：实际候选分支/HEAD及相关dirty、命令/入口、fixture、调用方、request/operation的非敏感关联、预期与观测、fake请求数、实际来源、退出码、失败/未到达/过滤、证据路径。正文/密钥不进日志；测试内可断言合成wire，落盘只留必要形状与计数。真实质量、原生使用、远端交付分别记录。

## 9. 调度与停止条件

依赖顺序为P1→P2→P3→P4→P5；前端在P2 DTO明确后可与Rust独立写入。最多两名实现者，授权/Session/锁/两锁文件始终同一写者，主线程统一集成和重构建。每个可独立验收结果完成后只复查其实际风险；跨入口安全边界尽早独立审查，最后不机械重复全库。

若出现现有语义冲突，保留反例并集中提出具体决定；不通过增加全局hash/gate或删安全检查解围。资源/锁失败只在条件变化或有新假设后复跑。达到V1/V2后停止本片，不自动开始daemon、研究、MCP全平台或多轮模型agent；V3和原生/质量缺口保持可见。

## 10. 本次计划编制记录

- 本轮只读核对当前Git/STATUS及S1接口、pending/worker、事件与测试入口；沿用上轮分析，未重复全仓调查。两个只读子任务均为 `gpt-6.1-sol / high`：接口调查与批准/生命周期反例核验。
- 发现并纳入：片段T1无intent；普通draft/segment尚未纳入Runtime pending owner；UI不能以桌面Caller直接消费HTTP准备；响应丢失需要事前request_id；新agent凭据不能继承旧Memory/遗忘权限。
- 本轮证据与评审摘要保存到 `E:/SoulSyntheticLab/2026-10-25-s1-api-plan/planning-evidence.md`；[独立计划评审](../reviews/2026-10-25-s1-api-plan.md)首次定位2个阻塞缺口和1个协议歧义，已据原反例修订并经受影响复核确认在计划层闭合，无剩余已定位缺陷。24项验收仍全部未执行，不把文档复核当作实现或测试通过。
- 本轮未执行代码、构建、测试、服务、真实数据、模型请求、研究或远端操作。新增计划/评审记录与导航是文档工作，不改变已有R4、PRODUCT_LOCK或正式验收状态。
