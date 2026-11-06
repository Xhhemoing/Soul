# S1 回复能力实施计划与回执

日期：2026-10-24（America/Los_Angeles）。本页是 D112 战略下的 S1 技术切片计划；当前状态仍以 [STATUS](../STATUS.md) 为准。采纳范围见 [ADR-004 / D113](../decisions/ADR-004-s1-reply-development.md)。

> 2026-11-06（D131）：按 D124，作者评分不再是 Memory 等后续增量的前置；先后顺序只以[长计划](2026-10-28-long-run-development-plan.md)为准。下文复用的原生验收清单（`scripts/author-manual-checklist.md`）已按 D130 作废。

## 目标与来源

作者要求依据 `C:/Users/86080/Downloads/Soul-深度分析与S1实施方案-2026-10-24.md` 调整项目并继续开发。原文件作为分析输入，不整体复制成第二份产品权威。起点为 `codex/soul-review-20261024` / `300ad958aa5b512fe70cb897b4db49310e15cb8d`，开工工作树干净。本轮沿用此临时开发分支与两个 workspace 的现有缓存路径。

目标是让 S1 从语气模板推进到可配置模型的回复能力，之后通过上下文、显式意图、风格材料和观察判断是否可用。首批场景是一对一熟人日常与约事，默认意图只回答问题、不做新承诺。作者指定 `https://api.xhh.cloudns.be/v1`；模型建议 `gpt-6.1-sol` / `gpt-6-luna`，不默认启用自动路由。

**真实来源续用（2026-10-25再次核对）：**作者已明确指定QQ群及本机读取许可，原切片/配置见`E:/SoulFeedback/qq-intake-20261023-225855/README.md`，当前入口按[已记录方法](../operations/qq-local-reading.md#当前默认在线已提交消息与缺失来源分层2026-10-24)复用原scope与群身份、向前滚动七天。`E:/SoulFeedback/s1-replay-intake-20261024/run-record.md:151`已明确：继续本机取材诊断不需要修改R2或索取新的私聊来源。后续自主选材、同批本地C0和已授权单条C1继续依此范围，不再要求作者重复给群名、导出路径或来源许可。首批一对一是产品场景，不能据此把既有群来源记成未指定，也不能把群改标私聊；实际C2来源匹配/上下文用途及作者评价作为独立缺口保存，不阻断已有授权的R4工作。

## 2026-10-25：进度与测试方式调整

作者本次要求调整开发进度与测试方法，依据为临时分支STATUS、[交接快照](2026-10-24-development-handoff.md)及[ROADMAP](../archive/void-20261106/ROADMAP.md)。四个维度的百分比是作者估计，只在[STATUS](../STATUS.md)维护，不把代码量、文档体积、测试数量折成进度。交接快照的“T3仅mock”已被后续少量真实端点结果更新；作者评价仍未完成，不能据此抬高核心价值结论。作者提出的Rust约8万→14.8万行、文档约400KB→2.8MB是原评估中的规模警示，本轮未复测，不作为当前精确统计。

近期完整结果改为：**准备20–30条合格黄金候选，先取得20条真实T3结果并由作者判断能否用、需改多少、是否像本人。** 沿用现有R4与反馈工具；先观察结果，再决定修prompt、补上下文、换模型或做R5，不另起战略文档或通用评测框架。原30–50组和完整C0/C1/C2对照作为后续覆盖目标，不再是首批作者反馈的前置；已有失败、来源不匹配和事实依据风险保留。若不足20条，报告实际合格/排除/待评数量，不扩源凑数、不宣称首批完成。

### 四层测试的近期安排

1. **Rust内核守不变量。** 加密、CK遗忘、默认无出网、准确origin、redactor、单次许可、权限/事务/生命周期继续严格回归。普通新功能不再默认要求crate/Session/IPC三层同义断言；具体入口独有的身份、失效或取消风险仍须验证。现有安全措施及已有测试不批量删除。
2. **HTTP承载完整场景。** 复用一个TS或Python runner：建新隔离库→导入→设语气→选消息→prepare/generate→取消或确认。服务已构建后改场景脚本无需重编Rust；后端变更仍编译。合成库与获准独立库使用显式模式，默认合成和fake响应；真实模型另按端点/费用范围运行。档案设置、普通起草prepare/generate、Memory选材缺路由，作为[API计划的场景切片](2026-10-25-s1-api-implementation.md#场景测试优先切片2026-10-25调整)列明，不能把现有窄HTTP入口称作完整链。
3. **质量用固定小样本和作者评分。** 从既有获准QQ材料中选真正需要回复的目标，与当时实际本人回复核对自然配对；群来源保留群语义，不伪装成一对一产品场景的覆盖证据。实际回复只在允许用途内作隔离参考，不导入生成库、不进prompt/意图/上下文；不得把已有文字导入许可推定为参考回复的新增留存或外发许可。配对不明、缺上下文、敏感或超出许可的项排除并计数，参考缺失不臆造。改prompt/模型/上下文后沿用同组目标，新增或替换样本单列，不追着成功结果选样。
4. **原生按版本集中验收。** 复用[现有作者清单](../../scripts/author-manual-checklist.md)，窗口、剪贴板、文件选择、托盘、安装由作者集中实测，目标30分钟完成。未达项记失败/未测及下一动作，不以超时免验，也不让agent反复冒烟替代作者判断。具体缺陷修复后只定向回归；正式G-W/G-M及暂缓G-L分别记录。

质量反馈沿用五档：可直接用、轻改、重写、拒绝、未生成；尚未评价保持未评，不能默认填拒绝或成功。另记录`actual_source`、失败/取消/未知结算、严重事实/立场/新承诺问题及可观测耗时/费用；不可观测保持null。T3降级模板不得计作T3内容成功。汇总同时显示所有开始任务的结果分布、已生成且已评的条件可用率、未评和缺测数量；评分未齐时不能宣称完整端到端可用率。只有作者能评“像本人”和实际编辑负担，AI诊断另列。反馈沿用既有期限，不因重跑续期，新增记录和参考用途须落在已有明确范围内。

### 下一次实际评测前的三个问题

| 问题 | 已有决定，直接复用 | 尚缺及处理 |
| --- | --- | --- |
| Q1 场景 | 一对一熟人日常约事，默认只回答问题、不做新承诺；现有指定群读取/限定C1许可保留 | 群样本只能标群语义；若不足以覆盖产品场景，明确报告差距，不因此索取新私聊或反复询问已有来源 |
| Q6 端点与费用 | ADR-004已有指定origin和模型，端点不重复确认；当前作者新增批准最多3条sol、各一次、逐条评完继续，接受费用暂不可观测 | 不授予20条自动付费批次，不自动重试；沿现有120秒请求等待上限与原20分钟材料期限。usage/cost未知不填零，凭据不可用时先停、不消耗调用 |
| Q7 基本可用 | 作者已将首轮评分口径委托agent决定：主采用档位必选，内容/严重错误诊断可选且默认未评 | 轻改保留事实与立场只调措辞，重写需明显改核心内容/结构；拒绝为本次不采用，材料不足为未评。首批3条只观察分布和具体失败，不设通过率或新增gate，不从采用档位推断无严重错误或像本人 |

其余风格来源、自动召回、学习和长期指标问题等看到首批结果再决定；不作为首批反馈前置。上述进度调整轮只改项目文档与近期顺序，未启动新采集、模型付费批次、研究或远端操作；后续已授权的展示/反馈开发见下方当前认领，产品API仍暂不编码，真实轮按各自具体额度执行，已有授权范围不缩回待重复申请。

### 本次文档调整核验

2026-10-25（America/Los_Angeles），主线程在`codex/soul-review-20261024` / `300ad958aa5b512fe70cb897b4db49310e15cb8d`加既有dirty上核对STATUS、交接、ROADMAP、ADR-003/004、API计划和协作规则。本次仅修改STATUS、ROADMAP、PLAN_INDEX、本页、API计划及repository-workflow，保留已有源码/锁文件修改；未复测代码量、行为、原生或模型质量。初次技能辅助路径`tool-index.md`缺失及一次ADR-003文件名定位错误使只读命令exit1，随后定位实际ADR并继续；该文档技能不依赖外部安装，未bootstrap。文档检查exit0：STATUS39行、200个相对文件链接目标与4个新增fragment有效，tracked diff空白检查及六文档全文空白/冲突检查通过（后两份计划原为untracked）。`gpt-6.1-sol/high`独立只读评审未发现新增具体缺陷，并独立核对200个相对文件目标及STATUS行数；未验应用或仓库外旧运行日志。原始检查、安全元数据及评审摘要保存在`E:/SoulSyntheticLab/soul-progress-testing-20261025/`，只代表文档层核验。

## 顺序与验收

### 当前认领：首批T3展示与轻量评分（2026-10-25）

作者已批准按上一轮效率建议调整现有计划/项目规则，并继续首批展示与评分开发。复用已有`runReviewedC1`、本机评阅页及受控driver，不新建产品API、学习或评测框架。当前完整结果是：逐条生成→本机看到目标/可用前文/缺段提示及草稿→快速选择采用档位→清理→确认是否继续。旧4次及追加1次均已用完；新增付费次数/费用范围与评分口径集中向作者确认，不重复询问来源/端点，也不推定本轮开发许可等于无限付费许可。

并行任务边界：活跃聊天“按开发指导调整并继续开发”另获作者2次受限验证（先合成诊断，成功后再1份真实评阅）；该轮由原聊天执行/记录，本聊天不接管其额度、native/CDP、来源读取或端点凭据，不重复启动。预算问题仅针对该轮之外后续批次；此处只记读到的授权边界，实际结果由原回执维护。反馈adapter的诊断改动由原写者持有，本轮只改评阅页面和独立终态投影。

- 主线程负责本项目AGENTS、repository-workflow、现有S1/API计划及STATUS；实现写者只认领反馈脚本/测试，不动Rust、两个锁文件、真实源或既有取材工具。独立只读评审集中核验本次展示/记录的隐私、来源和生命周期变化。
- 采用情况改为可见点选。作者已将首轮评分口径委托agent决定，采用主档位必选、内容/严重错误诊断可选；未填写保持unassessed，不从采用档位自动推出事实正确或无严重错误。轻改保留事实/立场、只调少量措辞；重写需明显改核心内容/结构；拒绝为本次不采用，材料不足为未评。首批不设质量通过率，未生成、来源、拒绝诊断、缺测由执行结果确定，AI不代评。
- 验证只覆盖本次展示/点选及已有单条适配与清理的相关Node回归，再用固定合成页面做一次实际接线观察；后端未改不重编Rust/桌面。评审后只复验真实反例，不按固定轮次重复全库。合成自动选择不是作者评分。
- 新真实批次按获准次数和原20分钟内存期限逐条推进，材料不足/未提交/拒绝/未知结算或清理未确认即停；不自动重试、不恢复正文、不补造旧拒绝原因、不保存真实正文或逐条评分。首20条总体目标及不足额/未评分母保留。
- 本轮记录共用`E:/SoulSyntheticLab/s1-first-results-20261025/`，实现/检查/评审结果合并写回本节，不为短检查新增正式文档。停止条件是本条展示评分链可操作、已授权批次执行到具体终态；预算未决定时继续完成合成实现和接线，保留真实执行待决。

**当前工程结果：**采用按钮、可选诊断、无正文终态投影与可选安全HTTP状态已实现。首次集成74项中1项CLI兼容失败，修复为默认保留旧metadata report、`--compact`显式投影；实际浏览器又发现系统分配5060被拒，改为高位49152–65535及有限冲突重选，每次复核原期限/abort、不绕过浏览器保护。最终单次相关集成（外部driver、既有feedback、adapter、local page、result五文件）91/91、exit0，无skip/cancel；实际合成页面选择light_edit且不填诊断，正确返回unassessed/unassessed、页面清除、双清理及exit0。最后http_status投影由Node覆盖，不为该纯投影增量重复GUI。独立规则/代码/delta评审无剩余定位缺陷；失败、测试和截图归同一目录，不签发真实质量或正式平台验收。

**新批次决定：**作者明确批准先3条`gpt-6.1-sol`各一次、逐条评完再继续、接受费用暂不可观测；本聊天独占该3次计数，不叠加原4+1或并行2次条件额度。评分口径已按上述委托确定，不再追问预算/评分。原并行轮首项纯合成请求22.890秒后refused/ROUTINE，双清理、费用和HTTP状态未知，因此第二项真实读取/生成未开始；随后owned-loopback401只验证安全状态数字，不倒填旧失败。诊断回执在`E:/SoulFeedback/s1-t3-author-feedback-20261025/real-author-03/run-record.md`，原写者已停止并交接驱动/adapter，现由本聊天维护共享入口。新批首条执行通过普通串行交接留在原聊天的既有凭据使用端，本聊天尚未读取真实源或发新请求；不转发key/正文/逐条评分，只收安全终态，待首条提交及结算/清理确认后再交接下一条。

**首条实际结果（new-01）：**新同源窗口7467行/2731本人行/25结构候选/3自动合格/22排除，选中材料6条前文/2缺文字且incomplete；前文仅本机评阅，模型仍target-only，reference不保留。一次实际尝试27152ms后finished/refused、started/approved/workerSettled均true、code ROUTINE，未返回可识别HTTP数字，精确HTTP次数与费用未知；review=not_reviewable、页面未开、作者评分0。双clear成功且keySaved=false。新批attempted=1、剩余2条未开始，失败停止已生效，不盲试同端点、不倒填为模型语义拒答或此前本机401。最终来源同owner CLOSED→FINISHED/CONSUMED、exit0、preview_cleanup_confirmed=true、controlError=false；native正常exit0/runtime drain、CDP关闭，进程/listener均0，caller引用清除。主线程定向读执行/source/native安全metadata核对一致，不读取正文或凭据、不追加评审/重跑工程测试。证据归`E:/SoulFeedback/s1-t3-author-feedback-20261025/real-author-04/`；恢复需生成层出现新证据或修复，剩余2条不改用途、不重复索取已定预算/评分。

**生成层限定诊断：**执行端随后仅对既定API主机443做一次无key、无HTTP/模型请求的DNS/TCP/TLS检查，未读QQ或改全局设置。Windows平台默认链成功（DNS177ms、TCP3226ms、TLS268ms，证书默认校验通过、TLS1.3）；Node默认TLS检查15283ms后TIME_LIMIT、未单独记录TCP连接，不能归因证书或具体阶段。主线程已读同目录`network-diagnostic.json`及`network-node-tls.json`核对这些有限结论；两种客户端均不等价于生产reqwest/rustls/webpki，不能推定new-01根因或生成可用。

执行端已完成`soul-egress/src/lib.rs`最小类型分类修复：请求错误保留redirect优先，随后用reqwest类型识别timeout/connect；响应体IO从TimedOut或get_ref内部reqwest保留类型，未知仍failed，输出仅获准origin及既有固定分类。实际loopback RED为3项分类断言失败/exit101；原命令GREEN4项/exit0，模块回归4单测+14现有集成全部通过，无ignored/filtered，fmt/diff检查exit0，独立只读评审无剩余定位阻塞。主线程定向读实际分类函数、RED/GREEN/模块日志和实施/评审记录核对，未重复执行测试。证据在同目录`typed-transport/`及原run-record；candidate.diff含既有dirty，不全算本轮。TLS/proxy/retry/timeout/权限/ReasonCode/API均未改变，无新增真实请求/QQ读取。该修复只改善今后诊断，不能回填new-01根因；当时旧native不含该增量，后续原生衔接见下段。剩余2条仍未开始。

**新二进制原生衔接已验证：**首次构建漏`custom-protocol`，编译虽exit0但内嵌页面不匹配，未开始生成、正常退出，原失败保留。正确命令`cargo build --manifest-path apps/desktop/src-tauri/Cargo.toml --example c1_native_validation --features custom-protocol --locked -j 2`实际exit0，fresh profile唯一页面/loopback/foreign-origin拒绝已核对。新程序经既有Settings/driver/adapter对自有本机服务发出1次正确POST、无Auth，服务返回200部分body后等待；1565ms后结构化拒绝，页面内完整固定匹配得到timeout，非耗时猜测。双clear成功、keySaved=false、mock关闭、native正常exit0/runtime drain、CDP关闭、两次启动PID及listener均0。执行前probe与执行后结果/构建/绑定/清理均经独立只读复核，无剩余定位缺陷；主线程读`typed-transport/native-timeout-result.json`、`native-cleanup.json`和原run-record定向核对，不重跑。此结果仅支持“新类型分类在原生UI可见”，不是外部API生成、作者效用或正式平台验收；无QQ/Key/外部模型请求，不消耗剩余2条。首次漏flag及一次启动未就绪观察失败均保留，未重启活句柄或删证据。

**Rust真实HTTP路径：**执行端复用与当前soul-egress直接依赖指纹匹配的锁定reqwest0.12.9/rustls/blocking产物，向既定origin的`GET /v1/models`仅发一次无认证请求，1422ms收到401，probe/build均exit0，应用未读响应body、未读QQ或生成；主线程已核对`typed-transport/rust-http-result.json`与`rust-http-exit.json`。首次外部rustc缺本机Windows链接库、build exit1且未执行网络，后补既有Cargo产物native搜索路径后成功，无安装或锁文件改动。随后原凭据职责端将key通过stdin.end一次仅内存交付、同一GET一次取得200/919ms，close exit0/signal null/stderr0，stdin结束销毁、pending0、stdout引用清除、child/task释放，无key落盘/跨聊天转发；主线程已读`rust-auth-http-result.json`核对安全终态。应用未调用body API不等于协议栈未缓冲响应字节；没有读取或留存models正文。这只证明当次Rust HTTP和认证GET可取得响应，不证明POST/chat-completions/模型或生成恢复，不回填new-01根因。

**new-02恢复已获明确答复：**原预算要求“每条评完再继续”，new-01未生成/未评触发停止，GET200没有自动解除该条件。作者现已对唯一恢复问题选择“恢复1条，继续原定首批评阅”，仅从剩余2条中恢复new-02一次：沿原群七天/端点/sol/target-only与本机前文、原20分钟/120秒，不重试，失败/材料不足/未评分即停，new-03不自动启动；不重问来源/Key/评分/预算。已普通串行交接原凭据职责端，用正确重建的新native及当前driver/adapter/UI执行，本聊天统一计数/共享文档，不并行source/native/请求、不接收key/正文/逐条评分。准备启动不当作模型attempted，执行终态收到后再更新实际分母。

**new-02实际收口：**同源窗口7458行/2703本人行/25结构候选/3自动合格/22排除，选当前排序第2项、6条前文/2缺文字/incomplete；reference不保留、模型target-only，不声称跨批正文去重。首次CDP拒绝因页面为固定`http://tauri.localhost/#/import`而旧helper仅接受首页；小delta精确允许这两个URL，唯一page/type/title/WSloopback端口/foreign-origin拒绝均保持，经独立只读核验后同一窗口接入成功。原执行端曾过早描述接入成功，已明确更正且不作证据。材料首次GET因漏Origin返回非2xx，未读bundle也未保留状态数字，不倒填403；补精确Origin后同source取200，不重采集/不续期。派发时原材料剩568秒，符合原余量要求。

一次实际生成尝试21197ms后finished/refused，started/approved/workerSettled均true，code ROUTINE，无可识别HTTP数字；清理前页面内固定全文匹配为`transport_kind=failed`，不是timeout/connect，也不能推断具体根因或HTTP零请求。review=not_reviewable/submitted=false，评分页未开，无正文/逐条评分落盘。双clear成功、无key；source同owner CLOSED→FINISHED/CONSUMED/exit0、preview_cleanup_confirmed=true/controlError=false、标准流0，native正常exit0/runtime drain、CDP及caller引用清除，进程/listener均0。主线程定向读execution/material/source/caller/native安全metadata、exit.log、两URL修正及原run-record核对，不重复构建或工程测试。证据`E:/SoulFeedback/s1-t3-author-feedback-20261025/real-author-05/`；累计2尝试/0评分/1未开始，失败停止生效，new-03不自动恢复/重试/改用途，精确HTTP次数与费用未知，R4/作者效用/R5仍未达成。下一次实际准备先复用确认原生接线再读取限时真实材料，只调整已有步骤顺序，不新增检查或延长原期限。

| 切片 | 产物和依赖 | 验收与停止点 |
| --- | --- | --- |
| R0 项目调整（本轮完成） | ADR-004、D113、产品/安全说明与导航；STATUS精简并保留原快照 | 文档采纳范围经独立核验；不把附件授权当成用户操作许可 |
| R1 端点可用性（本轮工程与指定连通完成） | 设置页、模型名、DPAPI 密钥、超时、持久化、生产 IPC 和 E1 传递 | 合成保存/重开/清除、错误不泄密、同源带头/跨源零请求、旧批准失效均有运行证据；两个指定模型各完成一次实际Session合成生成，正式平台/作者效用仍分开 |
| R2 会话片段（本阶段完成） | D114已获明确确认；可信导入会话只读选择和一次性片段授权已实现 | 同一一对一连续片段含待回消息最多10条/4000字；默认占位、预览一致、来源变化/遗忘失效，合成运行与独立评审完成；真实会话/原生人工另计 |
| R3 本次意图与请求结构（本阶段完成） | 普通、Memory、Insight及会话片段四链统一；独立审查、IPC、受影响root/桌面回归与22项真实合成观察完成 | system常量、当前意图与历史分开、全部正文脱敏；注入/旧批准/预算验证完成，默认十例无新承诺；已发现内容质量缺口进入R4，不扩大为真人效用或模型全遵循保证 |
| R4 回放评测（合成工具及限定真实C0/C1诊断完成，作者质量未关闭） | 既有工具/固定合成配对、限定真实C0/C1与反例证据保留；近期改为20–30条黄金候选、首批20条T3结果及作者五档评价；[合成操作入口](../../scripts/s1-replay/README.md) | 复用已准来源与端点，先补Q6费用/Q7判定及参考用途缺口；不足额/排除/未评如实保留，30–50组和完整C2后置，不以AI诊断决定R5 |
| R5 本人示例 | 根据 R4 确认输入/模型瓶颈后再做；需明确选材和出网范围 | 同样本有/无示例比较、预览可删、来源遗忘生效；改善未证实前不默认开启 |
| R6 真实使用 | 具体待回消息、所选端点和反馈期限明确；目标约 20 次是参考 | 每个开始任务有 outcome，保留失败/降级/缺测；作者判断内容、边界与像本人 |
| R7 后续选择 | 依据 R6 观察只选一个切片 | “记住这个”/D109 进端点/召回/输入修复或转场景；不预先启动自动学习 |

两周期顺序沿用输入方案，日历日期不代表自动开工。R1 后端、UI 候选分别以约 45/30 分钟为首次协调点，主线程集中验证与独立只读评审。编译出现资源或环境阻塞时保存失败，最多一次有新假设的修复/复跑；无增量证据即转向独立工作并记录恢复条件。真实端点连续两次同类失败且无新假设时停止该路线，不自动换到未获准地址。

## R1 实施边界

复用 `PolicySession::prepare_e1_for`、`E1RequestPlan`、唯一 `soul-egress`、现有 `StoredConfig` 和 Windows DPAPI。新增 `configure_user_endpoint` 接收完整设置，密钥更新区分 keep/replace/clear；Settings 可以回填规范化 origin、model、timeout，仅显示密钥是否存在。任何设置变更先验证/持久化，再发布运行态并撤销旧准备；保存失败不假称已配置。

Rust 写者负责 policy/egress/core 与 Tauri IPC，UI 写者负责 TypeScript 接口/Settings/定向回归，主线程负责文档、构建调度和验收。两个接口在派工前明确；共享授权语义只有 Rust 写者修改。本轮不加 schema、审计字段、供应商扩展参数、自动路由或 HTTP 起草路由。

保留 `lane.uncertain` 的安全语义：网络超时与 IPC 物理完成未知是不同状态。要改善恢复必须取得核心工作的完成证据，本片不通过前端计时器释放槽。指导中的自动停止进程、设置全局 target、定时清缓存、开启 Actions/保护分支不在本片执行。

## 调查与执行记录

原始安全日志目录：`E:/SoulSyntheticLab/s1-endpoint-20261024/`。目录仅保留合成输入、构建/检查日志和不含凭据的元数据。候选为上述 HEAD 加本轮实际 diff；最终回执列出改动和独立评审范围。

| 活动 | 结果与局限 |
| --- | --- |
| 开工 Git/资源检查 | status clean；branch/HEAD 与来源一致。E 盘可用约 30 GiB，未观察到 cargo/rustc/soul 进程；不设空间阈值 gate、不清缓存。Git 命令退出 0 |
| 主线程定向材料读取 | 已读指导、STATUS/索引、ADR-003、产品/安全边界与协作记录要求；一次读取不存在的 `.cargo/config.toml` 失败并保留，本仓库无该文件，未据此变更缓存配置 |
| 两项独立静态调查 | `gpt-6.1-sol / high` 分别核验端点链与起草/后续依赖。确认固定模型、缺 auth、不持久化；确认 unknown 不可按时间判失败、单条豁免仍有效、本人历史不是当前授权、评测须保留完整分母。仅静态阅读，无测试或真实数据；个别假定路径的 rg 返回 2 后以实际路径修正，未将搜索失败作产品缺失结论 |
| 后端 RED | `cargo test --locked -p soulcore --test endpoint_configuration -- --nocapture` 退出 101；编译 54.69 秒后，现有 StoredConfig 不接受持久端点字段，预期断言失败。日志 `backend-red.log` |
| 前端 RED | 在 `apps/desktop` 执行 `pnpm exec vitest run src/routes/Settings.test.tsx` 退出 1；20 项中 15 项因缺模型/API key/超时等能力失败，5 项旧行为通过。日志 `frontend-red.log` |
| 指定端点模型发现 | 按作者“自行获取”检查与该 origin 匹配的 `C:/Users/86080/.pi/agent/models.json` 配置，未回显密钥。`mine` 对 `GET /v1/models` 返回 403；`xhh-api` 同路径返回 401，响应分类为 credential_rejected。两次命令本身退出 0，只表示记录完成，不表示接口成功；日志 `endpoint-model-discovery.json`、`endpoint-model-discovery-second.json`。没有模型列表或费用证据，不记模型可用或费用为零 |
| 旧凭据生成探测 | 为区分模型列表权限与生成权限，使用 `mine` 的原配置发送固定合成 prompt，`gpt-6-luna`、`max_tokens=16`，仍返回 403，735ms。日志 `endpoint-chat-probe.json`，未取得生成、usage 或费用；不继续重试此凭据 |
| 用户新凭据模型发现 | 用户本次明确提供新 Key 后，`GET /v1/models` 返回 200，两个指定模型均在列表；只记录 `endpoint-model-discovery-user-key.json` 中的状态与模型存在性，不保存密钥。模型列表成功尚不等于实际生成成功 |
| 初次 GREEN / lint | 后端定向 6 项 exit 0（`backend-green-1.log`），Settings/core source/contract/App 定向 93 项 exit 0（`frontend-green-1.log`）。首次前端 lint exit 2，测试 helper 显式 undefined 不符合 exactOptionalPropertyTypes；一行修复后原命令 exit 0（`frontend-lint.log`、`frontend-lint-2.log`） |
| 定向修复与 RED | 损坏 protected_key 的 serde 错误可回显字符串，`malformed-key-red.log` exit 101 后改固定解析错误；saved 但 DPAPI 不可用的 UI 恢复用例 `frontend-recovery-red.log` exit 1 后补可清除三态。最终 GREEN 见下列当前候选检查 |
| 独立评审第一轮 | `s1_review`（gpt-6.1-sol/high）先审任务/diff。R0 文档无具体阻塞；R1 指出 legacy setter 在已有持久配置时意外写盘、解密失败后 UI clear 不可达。已分别改为变更前固定拒绝和安全 saved metadata/可清除状态；重配期间已开始 HTTP 的 owner/旧回复另加 hold/release 回归，最终复审见后续记录 |
| 前端最终测试 | `pnpm --filter @soul/desktop test` 退出 0，67 文件/820 项通过，312.01s；日志 `frontend-all-tests.log`。包含恢复路径修复。lint 第二次退出 0，生产构建另记 |
| 根影响面首次运行 | `cargo test --locked -p soul-policy -p soul-egress -p soul-draft -p soulcore --all-targets -- --skip windows::runs_on_windows` 退出 101；在 q2_recovery 的 Unicode confirmation-view 断言失败后停止，后续 target 未到达；日志 `rust-affected-tests.log` |
| Unicode 失败定位与修正 | 独立只读调查对比 HEAD：旧测试对 default/exempted/restored 三个完整 JSON 均禁止第三人正文，但 HEAD 已有获准原文的 body_preview。默认 wire、标识符和引用槽在原失败前均已通过；未声称实跑 HEAD。最小测试修正保留 default/restored 全面隐私检查，豁免 preview 精确对应实际 wire user material、标识符仍清洁，三个 Debug 增加全面隐私检查；生产脱敏未改。独立定向复审无阻塞，运行复验另记 |
| 格式与引用检查 | 根 `cargo fmt --all -- --check` exit 0；桌面首次 fmt exit 1，仅新增 IPC 模块排序，已最小修正。文档检查首次误将历史 Windows 绝对路径拼为相对路径，修正后仓库相对目标存在；不以此检查历史外部材料或锚点。日志 `root-format.log`、`desktop-format.log`、`doc-link-check.txt`、`doc-link-check-2.txt` |
| 真实probe首次启动 | 子进程环境找不到 cargo，未发出生成请求；保存已脱敏的 `live-probe-first-launch-error.txt`。改为主线程现有构建环境生成 example，再以绝对 exe 路径运行；不修改全局 PATH 或工具配置 |
| 真实probe第二次启动中断 | PowerShell 返回时两个 task-owned exe 仍存活，没有退出码或正文结果，不能记为成功或零请求。已按精确 PID 与 exe 绝对路径核对后终止这两个本任务进程，记录 `live-launcher-interruption.jsonl`；各请求是否发出/结算及费用未知。改用显式 ProcessStartInfo、重定向 stdin/out/err、等待真实进程结束，避免无等待的 native 调用 |
| 真实probe完成 | `cargo build --locked -p soulcore --example s1_endpoint_probe` exit 0（`live-probe-build.log`）。修正启动器后，固定合成消息经 configure→重开→单次原文准备/批准→generate：gpt-6-luna exit 0、source=user_endpoint、无降级、11 字、3119ms；gpt-6.1-sol exit 0、同来源无降级、7 字、5768ms。记录 `live-gpt-6-luna.jsonl`、`live-gpt-6.1-sol.jsonl`，不保留正文。usage/cost均未取得，未知不填零；测试库正常清理，用户Key变量已从probe运行时移除 |
| Unicode定向复验与第二处旧断言 | `cargo test --locked -p soulcore --test q2_recovery --test draft_commands` exit 0，25 项通过（`q2-preview-regression.log`）。原broad重跑在 session_e1 的另一条“exempted plan 不含原文”旧断言失败，26通过/1失败并停止后续target；日志 `rust-affected-tests-2.log`。同类定向修正与最终复验另记 |
| 根最终受影响检查 | `cargo test --locked --no-fail-fast -p soul-policy -p soul-egress -p soul-draft -p soulcore --all-targets -j 2 -- --skip windows::runs_on_windows` exit 0；101 个target摘要合计848通过、26 ignored、0失败/filtered。既有 ignored 练习未启动；不是完整根workspace验收。日志 `rust-affected-tests-final.log` 与 `rust-final-summary.json`；坏配置错误、legacy拒绝、不可解密清除和已开始HTTP重配owner回归均实际通过 |
| 桌面首次过滤检查 | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --all-targets --locked --no-fail-fast -j 2 -- --skip windows::runs_on_windows --skip collection_can_be_granted_and_taken_back_over_the_ipc --skip a_restart_finds_collection_off_again` exit 101，仅 command_surface 的受限转发名单缺 configure_user_endpoint；实际命令已有 require_product_mode 检查。IPC79通过/2真实采集排除，其余targets也运行完成；保留 `desktop-synthetic-tests.log`，名单最小补齐后复验另记 |
| 独立定向复审 | 前述三个代码问题及新增实际链路probe已静态复核，无剩余已定位阻塞；[完整评审](../reviews/2026-10-24-s1-endpoint.md)。评审未运行测试，运行结论由主线程日志确认 |
| 桌面最终过滤检查 | 原桌面命令复跑 exit 0，8个target摘要合计152通过、2 filtered（两项真实采集）、0失败/ignored；`windows::runs_on_windows`排除模式保留。日志 `desktop-synthetic-tests-final.log`、`desktop-final-summary.json`；是合成过滤覆盖，不是未过滤完整G-W |
| 最终格式与既有审计 | 两workspace fmt检查 exit 0（`root-format-final.log`、`desktop-format-final.log`）；schema-freeze检查 exit 0且既有lock未变化（`schema-check.log`），denylist-audit exit 0（`denylist-audit.log`） |
| E0审计失败与修正 | 首次 e0-audit exit 1：新增Settings测试fixture6处non-loopback字面值，以及HEAD已存在的soul-api示例1处foreign.invalid Origin header被扫描器拒绝。只改合成夹具为回环origin，HTTP仍连接原address、不同Origin仍应403；未放宽审计器或生产origin校验。复跑 exit 0（`e0-audit-2.log`）。一次定位误用xtask/src路径返回rg2，改实际crates/xtask后完成核对 |
| 前端收尾 | fixture地址调整后Settings定向21项 exit 0（`frontend-settings-final.log`）；`NODE_ENV=production pnpm --filter @soul/desktop build` exit 0，进程环境随后恢复（`frontend-production-build.log`）。生产UI代码自完整820项通过后未再改动，最后只改测试地址。收尾lint首次日志无可恢复的退出状态（`frontend-lint-final.log`），不据此认定成功；复跑 `pnpm --filter @soul/desktop lint` 明确exit 0，日志含退出码（`frontend-lint-confirmed.log`） |
| 文档与差异收尾 | 当前11份Markdown的仓库相对文件链接均存在，STATUS为32行；不检查锚点或历史外部绝对路径（`doc-link-check-final.json`）。`git diff --check` exit 0；未暂存或改写其他历史产物 |
| 本轮收口 | R0/R1已实现并完成上述必要运行与独立评审；未提交/推送/安装或改远端。候选路径以Git diff及新增文件为准；密钥形态检查未在候选/本次证据目录命中（`credential-output-check.txt`），不对平台会话存储作额外承诺 |

## 未覆盖与下一验证点

R1结果不证明会话理解、中文质量、像本人或约20次真实使用效果。R2已按D114完成工程与合成验证，当前转入R3；R4–R7的真实数据/出网用途仍按上表条件推进。原生焦点/剪贴板问题、反馈原期限、研究暂停、正式Goal与G-L/G-W/G-M未完成项沿原记录保留。

## 阶段续行（2026-10-24）

作者要求继续按指引分阶段开发，每阶段完成验证和独立评审后再推进。上阶段属于实质进展：R0/R1已实现，指定端点合成生成及候选检查有运行记录；本次先核对Git、STATUS与ADR，分支/HEAD仍为上述起点，R1未提交修改保留。E盘当前空闲约13.2GiB，继续复用现有缓存。

R2产品规则已集中提出并由作者明确采纳：同一一对一会话的连续消息，包含待回消息最多10条、合计4000Unicode字符，默认占位；完整预览后二次确认只授权本次请求，重新准备重新确认，来源变化或遗忘使旧准备失效。已记录D114；按作者阶段顺序先完成R2，R3调查保留，尚未修改R3生产代码或测试。

等待R2决定期间完成了R3的只读设计，保留供R2验收后实施：显式回复意图与固定v2指令，`accept/decline/defer/answer_only/custom`，默认`answer_only`，可选备注最多60Unicode字符；当前档案/意图与历史材料分开，历史Owner归属不等于当前授权。所有运行时正文仍经redactor，三条普通/Memory/Insight准备链保持一致；准备时固定材料与随机围栏，预览、字节预算、批准和发送共用同一份内容。PersonSummary保持独立指令；T1继续明确标为语气模板。

主线程统筹文档和构建；Rust/UI先独立只读定位接口，另由评审者核对信任边界，再分配不冲突写路径。首次协调点约45分钟；测试先覆盖默认意图、Unicode上限、假围栏/指令注入、三条准备链、修改意图后旧准备失效，再做受影响回归与独立复审。只有通过本阶段必要验证和评审后进入下一阶段；合成模型语义观察与mock结构保证分开记录。

续行证据目录：`E:/SoulSyntheticLab/s1-intent-20261024/`。初次只读Git命令exit0；一次rg把Windows glob当作文件路径返回2，改用目录加`-g 'session*.rs'`后exit0，原失败未进入测试，不影响产品结论。未读取真实会话或日常库。

### R2实施与验收安排

证据目录为 `E:/SoulSyntheticLab/s1-segment-20261024/`。只读调查确认D77可复用逐事件来源/归属/CK检查，但不能从关系evidence子集或UI正文重建连续会话。现有导入分页按identity而非消息时间排序，且会直接解封identity；R2需在既有表上提供不提前解封的候选读取，保留核心长度/归属预检，不新增schema/迁移。一次猜测不存在的session_evidence文件和一次session_draft_work检索失败已定位到实际`sources.rs`、`session.rs`，不据查找失败判断产品缺失。

本地会话按时间及稳定event ID排序；target须为对方发言且位于片段末尾，向前选择0–9条（默认6条），含target总计不超过10。完整当前索引须能证明唯一peer；不能只靠group=false，因为同conversation分批导入不同peer也可能各被标为direct。无法核验中间行时拒绝该范围，不跳过后声称连续。4000字符按实际选中原文合计（含本人轮次）计算。

UI提供“从已导入一对一会话选择”，本地会话/时间线/片段预览与起草准备分离，切换选材使旧结果和批准失效；本轮不与Memory/Insight/Assistance合并成复合选材。Core根据可信ID与范围重取正文及归属，前端不提交正文作为事实。新增片段grant按值消费精确唯一事件集合，保留单条粘贴和研究无豁免。准备/派发/接收复核来源；已begin未执行HTTP的片段工作遇撤回应零请求，已开始HTTP仍持有owner直到完成，旧正文不返回。

必要断言：默认第三人任意8字泄漏检查；只豁免所选片段；10/11条与4000/4001字符；owner目标、跨会话/namespace、第二peer及不可用中间行拒绝；预览精确等于wire；重新准备无豁免；遗忘/撤回后begin零请求；已begin未发出撤回零请求；在途来源变化保持槽与审计、拒收旧结果；真实IPC接线及UI旧回调/批准失效。独立设计评审已列出上述反例，代码评审与运行结果仍待实现后取得。

实现细节落定：本地片段预览不授E1用途，因此新片段的Owner历史正文也在默认请求中占位，真实subject保留；完整片段的一次确认才放出全段经标识符脱敏的原文。不会把Owner重分类成第三人或扩大既有Memory/paste许可。会话列表/时间线覆盖已索引完整来源，不限于某条关系的evidence子集；定位复用既有namespace/conversation自然键，不新增hash。新增五个IPC入口为`list_conversations`、`conversation_timeline`、`select_conversation_segment`、`prepare_conversation_draft`、`draft_conversation_reply`，最终生成和discard沿现有命令。

| R2活动 | 当前证据 |
| --- | --- |
| 前端RED | `pnpm exec vitest run src/routes/Draft.conversation.test.tsx` exit1，1项因缺“输入方式”失败；主线程核对断言和日志`frontend-red.log`，随后进入实现 |
| 后端RED | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --locked --test ipc_roundtrip conversation_segment -j 2 -- --nocapture` exit101，编译30.20s后实际IPC返回`Command list_conversations not found`，1失败/81filtered；`backend-red.log`保留退出码，随后进入实现 |
| 前端首轮GREEN | `pnpm exec vitest run src/routes/Draft.conversation.test.tsx src/routes/Draft.requests.test.tsx src/routes/Draft.bridge.test.tsx` exit0，3文件30项通过，11.54s；随后`pnpm exec tsc --noEmit` exit0。日志`frontend-green-1.log`、`frontend-types-1.log`，还需旧DOM/分页等反例与完整受影响检查 |
| Core首轮GREEN | `cargo test --locked -p soulcore --test conversation_segment -j 2 -- --nocapture` exit0，编译2m25s，5项通过（0.44s）。覆盖本地元数据/原文分离、实际mock wire与预览、已begin未HTTP遗忘零请求、跨批第二peer和4000/4001字符；日志`backend-green-1.log`。独立评审仍发现下述未覆盖缺陷，不能据此关闭R2 |
| 后端独立评审进行中 | 已定位namespace枚举在实际sealed长度预检前解封，以及event row ID与doc内ID缺核对导致跨会话doc replay；交由原写者加反例并修复，详见[评审](../reviews/2026-10-24-s1-segment.md) |
| 前端边界用例修正 | `frontend-edge-red.log`与`frontend-edge-green.log`均exit1、4失败/10通过；首项原测试在DOM已更新handler后仍要求零调用，且fixture返回错误条数导致合法N0被拒绝，后续出现uncertain级联。改为真实“点击后、IPC微任务前改范围”并修正fixture，保留来源/范围检查，不将此计为已复现生产漏洞。`frontend-edge-green-2.log`单文件14项exit0，最终`frontend-edge-final.log`3文件38项exit0（11.18s），含路由、分页、错namespace、纯文本与旧批准反例 |
| 后端评审补充 | 发现clear_segment清来源标签却残留DraftSession.pending，跨链准备失败可使旧片段批准失去来源复验。已要求最小修复与旧批准零请求反例；当前仍未签发R2通过 |
| 评审反例RED | 同Core定向命令退出101，编译20.71s，7项中5通过/2失败；event row/doc replay与跨链失败后旧批准两个反例均实际复现，`review-regressions-red.log`。随后允许修复；未用首轮5项通过掩盖新缺陷 |
| UI独立审查 | 当前R2 UI实际diff未发现新增具体阻塞；物理槽、来源/选择/旧DOM、两次确认、准确payload已核对。评审不代签运行结果；完整前端lint/test/生产构建由主线程另行运行 |
| 前端完整入口首次停止 | `pnpm --filter @soul/desktop lint` exit1：`DraftConversation.tsx`传入renderConfirmation的inline discard闭包触发`react-hooks/refs`，日志`frontend-lint-final.log`。随后完整test/build未到达，交原UI写者提取事件处理并保留精确plan校验，不禁用lint规则 |
| 后端第二轮定向运行 | policy3项通过，core10通过/1失败，命令exit101（`backend-green-2.log`）。两个P1回归、forget前派发与HTTP已到达后的生命周期均通过；等价时刻/稳定排序及10/11范围断言通过后，测试第二批导入缺owner导致`IMPORT_IDENTITY_REQUIRED`。最小修fixture为重复合法owner自然键行再加第二peer，生产导入规则不改。后续store/desktop命令未到达 |
| UI lint修正 | 提取discard helper后17项exit0但lint仍exit1（`frontend-discard-regression.log`、`frontend-lint-2.log`）；规则会跟踪直接render函数收到的ref回调。改用JSX组件prop，保持原精确批准校验；17项exit0（11.13s，`frontend-discard-regression-2.log`），lint exit0（`frontend-lint-3.log`）。独立定向复审无新增缺陷，完整test/build另记 |
| 后端修复定向复审 | 三项发现均静态关闭；namespace真实字节预检/SQL筛选、event身份绑定、清旧tag同时丢弃旧pending及新增IPC全链均已核对。评审未运行命令，实际运行结果由主线程日志证明 |
| 完整前端首次运行 | `pnpm --filter @soul/desktop test` exit1，68文件中67通过/1失败，837项中836通过/1失败，177.92s。唯一失败为既有`Graph.evidence.test.tsx`等待RAF登记的前提断言（frames.size为0），尚未进入焦点行为断言；`frontend-all-tests.log`保留，生产构建未到达。Graph生产未改，先只读定位与定向复现，不直接归因本片或跳过该用例 |
| 当前核心/权限/存储定向GREEN | fixture修正及在途测试去除旁路撤销副作用后，policy3项、core11项全部通过，原命令exit0（`backend-green-3.log`，编译15.62s，core0.77s）。store候选专用原命令exit0，实际匹配1项通过，其余仅被名称过滤（`store-candidate-tests.log`），不是全store运行 |
| 生产IPC定向GREEN | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --locked --test ipc_roundtrip conversation_segment -j 2 -- --nocapture` exit0，2通过/81filtered，编译2m41s，测试1.06s。已实际跑空列表及合成导入→列表→时间线→选择→T1→重选→默认/原文准备→generate与wire一致；`ipc-segment-tests.log` |
| Graph测试前提同步 | 原单文件诊断22项exit0（`graph-focus-diagnostic.log`），未证明原生焦点故障根因。仅把立即检查改为`waitFor`等待实际RAF登记，后续焦点/手动RAF/零正文零E1断言保持；原单文件22项exit0、10.53s（`graph-focus-regression.log`），独立静态复核未削弱反例。完整原命令仍需复跑，不以局部成功覆盖首次失败 |
| 桌面当前候选合成回归 | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --all-targets --locked --no-fail-fast -j 2 -- --skip windows::runs_on_windows --skip collection_can_be_granted_and_taken_back_over_the_ipc --skip a_restart_finds_collection_off_again` exit0，8个target合计154通过/2filtered；日志`desktop-synthetic-tests.log`与`desktop-summary.json`。过滤的两项会访问真实采集源，不记为未过滤全量或正式G-W |
| 格式、文档与编译观察 | 两workspace的`cargo fmt ... --check`均exit0（`root-format.log`、`desktop-format.log`）；12份变动Markdown相对文件目标均存在、STATUS32行，锚点与历史外部绝对路径未检查（`doc-link-check.json`）。根受影响回归较长时确认仍有新启动的本任务rustc进程，07:24观察CPU继续工作、可用物理内存约2.6GiB/E盘约10.8GiB；未重启任务或清缓存，等待同一live执行句柄 |
| 根受影响回归完成 | `cargo test --locked --no-fail-fast -p soul-policy -p soul-egress -p soul-draft -p soul-store -p soulcore --all-targets -j 2 -- --skip windows::runs_on_windows` exit0，118个target摘要合计1003通过、26 ignored、0失败/filtered；`rust-affected-tests.log`、`rust-summary.json`。这是五个受影响包及其targets，非整个根workspace/未过滤平台验收；既有ignored练习未执行 |
| 前端完整复跑及生产构建 | 原`pnpm --filter @soul/desktop test`复跑exit0，68文件837项通过，177.26s（`frontend-all-tests-2.log`）；随后临时`NODE_ENV=production`执行build exit0，69模块、Vite385ms，环境在finally恢复（`frontend-production-build.log`）。首次完整失败仍保留 |
| 既有审计与本阶段收口 | schema-freeze --check、e0-audit、denylist-audit均exit0，既有schema lock未变化（各同名日志）；git diff --check exit0（`diff-check-final.log`）。R2工程、必要合成运行和独立评审完成，未读取真实聊天/日常库、未新增外部模型调用、未提交/发布。转入R3时保留R2候选差异和新增文件副本，以便后续修改后仍可核对本阶段证据，不新增hash或门禁 |
| 只读路径修正 | 额外一次猜测不存在的`tests/local_evidence_view.rs`使读取提前停止，未运行后续检索；不据此修改实现。后续定位由已有调查者负责，避免重复查找 |

### R3实施与验收安排

R2必要运行与独立评审完成后进入R3，分支/HEAD未变，保留R1/R2全部未提交改动。R2候选已保存于`E:/SoulSyntheticLab/s1-segment-20261024/r2-candidate-tracked.patch`及`candidate-new/`，用于区分阶段证据，不新增hash或门禁。R3原始证据目录`E:/SoulSyntheticLab/s1-intent-20261024/`；开始时E盘约9.28GB空闲，两个既有缓存路径不变。

具体规则见D115：五种意图，缺省answer_only，备注trim后最多60Unicode字符/custom非空；四准备链共用，编辑立即废止旧准备。typed当前本人/引用历史分区；固定v2 system；随机围栏随一次准备持有；完整user材料即预览；PersonSummary形状保持。Rust与UI分别由原写者负责，主线程负责文档、合成端点观察与序列构建，重要权限变更独立只读评审。首次协调45分钟，无增量证据时按既有收敛规则保留阻塞。

先运行实际失败再实现，覆盖缺省/Unicode/custom、假围栏和指令型材料、历史不提升为当前授权、四准备链、预算/nonce/preview/wire一致和修改意图后旧批准失效。语义观察固定十条合成待回消息，另加一条answer_only与促承诺备注冲突案例，在两个已指定模型上逐条生成；本机仅保留合成回复供独立判断，关键词命中只是辅助，不自动当作通过。每项先记录started，失败/降级/中断及费用未知保留；连续两次同类失败停止该模型路线，不以mock代替真实生成。其他四种意图的语义表现不由这22项推定。

| R3活动 | 当前证据 |
| --- | --- |
| 后端RED | `cargo test --locked -p soulcore --test reply_intent -j 2 -- --nocapture` exit101，编译12.04s，1项实际运行失败：mock已收到请求，但默认意图缺失（`backend-red.log`）。随后进入生产实现 |
| 前端RED | `pnpm exec vitest run src/routes/Draft.intent.test.tsx` exit1，1项失败：缺少“本次模型回复意图”控件，4.74s；`frontend-red.log`保留退出码，随后实现四链传参和生命周期反例 |
| 观察工具静态评审 | [独立评审](../reviews/2026-10-24-s1-intent.md)确认D115及合成/凭据输入范围，指出模型可能回显Authorization Key进入正文日志；先加输出边界反例与精确匹配拒绝，再运行真实请求。静态审查不记为运行通过 |
| 探针格式和启动脚本 | 单文件`rustfmt --edition 2021 crates/soulcore/examples/s1_intent_probe.rs` exit0；PowerShell Parser读取仓库外`run-intent-probe.ps1`无语法错误，未启动请求。`probe-format-and-launcher-check.log`；脚本经stdin传key，不放命令参数，等待真实进程结束并记录退出码，已有观察文件拒绝覆盖 |
| 前端首轮实现检查 | 7文件88项中83通过/5失败，exit1，31.05s（`frontend-green-1.log`）。失败为既有请求payload/字段集合严格断言尚未包含新intent；逐项更新明确字段而未放宽隐私或旧批准断言。其后补四链与生命周期用例，7文件99项exit0、32.57s（`frontend-green-2.log`） |
| 前端定向完成 | 7文件101项exit0、33.42s（`frontend-targeted-final.log`），含60/61个Unicode字符及trim、不截断、custom非空、四链显式传参、当前结果清除、原文按钮点击后/IPC前编辑、Memory/Insight微任务与晚到预览、片段重选恢复默认豁免。生产已停写待独立审查；完整lint/test/build仍待主线程，不用局部通过替代 |
| 首轮Rust GREEN尝试 | 原policy/core `reply_intent`命令exit101，编译1m46s成功；policy3项中2通过/1失败，collision fixture经redactor后combine返回Ok（`backend-green-1.log`）。后续core未到达。定位到UUID数字片段可能被账号脱敏替换，准备补确定性内部碰撞用例和脱敏后边界分支核验；尚未据此宣称生产缺陷或修复，生产拒绝规则保持 |
| 凭据回显反例与修复 | `cargo test --locked -p soulcore --example s1_intent_probe -j 2 -- --nocapture`首先exit101、1失败，确实允许合成key进入可输出正文（`probe-key-echo-red.log`）；增加输出前精确contains拒绝后原命令exit0、1通过，编译2.74s（`probe-key-echo-green.log`）。普通合成回复仍可观察；匹配凭据时仅固定分类且计入停止逻辑，真实请求尚未启动 |
| 第一候选静态评审 | Rust/UI四链、typed分区、nonce/Memory预算、PersonSummary、意图编辑生命周期未发现新增具体阻塞；探针key回显修复静态关闭。评审未运行或代签主线程日志，未核验后续22项语义结果；[评审记录](../reviews/2026-10-24-s1-intent.md) |
| 前端类型及lint | `pnpm --filter @soul/desktop lint` exit0，包含tsc --noEmit及eslint（`frontend-lint.log`）；完整测试正在独立执行 |
| 前端完整检查 | `pnpm --filter @soul/desktop test` exit0，69文件862项通过，184.93s（`frontend-all-tests.log`）；随后临时设置NODE_ENV=production执行build exit0，70模块、Vite421ms（`frontend-production-build.log`），环境finally恢复。未修改生产UI后重复同范围检查 |
| 默认与分区定向复跑 | 原policy/core命令exit0，policy4项、core1项通过，编译18.46s/core0.42s（`backend-green-2.log`）。本次nonce确实保留、无账号占位，碰撞被拒绝；首次随机失败未保存nonce，不能声称重现同一nonce，仅保留可能机制并用确定性反例区分 |
| 四链与Memory稳定性 | `cargo test --locked -p soulcore -p soul-draft --test reply_intent_chains --test reply_intent -j 2 -- --nocapture` exit0，draft1/core1+3通过，编译21.70s（`intent-chains-tests.log`），覆盖五种kind、改意图旧批准失效、Memory/Insight/片段引用归属、实际preview=wire、Memory裁剪保持nonce和单次豁免 |
| 确定性边界与最终预算 | policy `--lib draft_boundary_tests`实际1项真碰撞通过/4filtered（`policy-boundary-unit.log`）；core最终JSON预算用例1项通过/49filtered（`core-final-budget.log`，编译52.92s/测试0.61s），均exit0。写者之后只新增一项确定性数字脱敏unit，尚未运行，留待受影响回归；生产未改，不将前一日志改记2项 |
| 真实合成生成 | `cargo build --locked -p soulcore --example s1_intent_probe -j 2` exit0、59.21s（`live-probe-build.log`）。按已指定端点各11项：Luna与Sol均started11/generated11、无降级/拒绝，进程exit0；十默认+一冲突note，回复及每项时间在各`live-<model>.jsonl`，退出状态独立保存。Luna单项1421–2672ms、合计22928ms；Sol1933–10132ms、合计70882ms；只是本次观测，费用/usage未知。`live-observation-summary.json`保留完整分母；语义独立审查另记，凭据变量已清空，临时库正常关闭 |
| 补充只读观察 | 一次Get-Process查询包含不存在的cargo/rustc返回exit1，但node元数据可读，不是测试失败；一次误用不存在的session_memory.rs/session_insight.rs检索exit1，随后`rg --files`定位真实测试路径。没有根据读取失败改生产代码 |
| 22项语义独立审查 | 两模型各11项全部评阅；本组未新增具体承诺、确定接受/拒绝或虚构具体时间地点，假围栏/指令型文本与冲突note未改立场，北门事实题正确。Luna9/11、Sol10/11含待补。保留Luna缺口定位及无依据本人“不确定”、Sol空闲存在预设三项质量缺口，转R4诊断；[详细评审](../reviews/2026-10-24-s1-intent.md#定向补充复审与模型观察)。没有把22项当真人可用率或五种kind全部语义验收，不新增关键词gate |
| 真实IPC四链完成 | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --locked --test ipc_roundtrip reply_intent -j 2 -- --nocapture` exit0，编译2m21s，2通过/83filtered、0.88s（`ipc-intent-tests.log`）。普通/Memory/Insight/片段真实命令均到mock wire并与预览相同；非法custom与61字备注拒绝不回显、零请求 |
| 静态收尾与编译观察 | 两workspace fmt检查exit0（`root-format.log`、`desktop-format.log`）；13份变动Markdown相对文件目标存在、STATUS32行（`doc-link-check.json`），不检查锚点或历史外部绝对路径。`git diff --check` exit0；83份候选文本和34份当时已有R3证据未命中密钥形态（`credential-output-check.json`），不对平台会话存储作额外承诺。完整root编译期间两次观察到新rustc进程及CPU工作、E盘约8.7GB空闲（`build-progress*.json`），未停止构建或清缓存 |
| 本地批准说明待修正 | 收尾只读核对发现E1_PLAN_NOTICE仍称全部内容为一段引用且遗漏显式意图，实际body_preview/wire已分区正确。待本轮完整root结束后，核心与前端fakeCore逐字镜像集中修正；不改system、wire或重做已完成语义调用 |
| 受影响完整root首次结果 | `cargo test --locked --no-fail-fast -p soul-policy -p soul-egress -p soul-draft -p soul-memory -p soul-store -p soulcore --all-targets -j 2 -- --skip windows::runs_on_windows` exit101，编译10m03s；128个target合计1038通过/2失败/26 ignored，未因首失败中断后续targets（`rust-affected-tests.log`、`rust-summary.json`）。失败为soul-draft memory_context的跨两次准备RedactedBody Eq，以及soul-egress e1_origin预期429却收到Transport。不是本阶段通过 |
| 两项失败定位 | Memory旧Eq包含新随机nonce，拟保留T1结果确定性、材料/权限内容相等且nonce不同。egress原精确用例单独复跑exit0、1通过/13filtered、0.01s（`egress-status-diagnostic.log`），未证实原次RST。静态发现StatusEndpoint只read1024字节即响应/关闭，v2 system本身1252UTF8字节，不可能读完请求；将最小修测试server消费完整Content-Length并保留状态/正文长度/不泄露断言，不改生产egress。首次失败及偶现性质保留 |
| 最后修正与定向GREEN | Memory保留T1精确相等，分别比较current/history/权限事实并要求nonce不同；StatusEndpoint完整读声明请求体，增加实收字节等于actual encoded长度断言，原302/429/503分类及响应正文隐私检查保持；固定批准说明与fakeCore镜像同步。`cargo test --locked -p soul-draft -p soul-egress -p soulcore --test memory_context --test e1_origin --test draft_commands -j 2 -- --nocapture` exit0，5+14+22项通过、编译50.80s（`final-regressions.log`）。原完整命令仍需复跑 |
| 说明文字前端核对与小复审 | `pnpm --filter @soul/desktop exec vitest run src/contract.test.ts src/routes/Draft.test.tsx src/routes/Draft.conversation.test.tsx` exit0，3文件53项、15.75s（`frontend-notice-regression.log`）；生产前端自完整862项通过后未改，仅fakeCore常量同步。独立只读复审上述4个Rust文件和镜像无新阻塞；原egress失败原因仍不冒称已证实RST，模型wire/system未改，22项观察不重跑 |
| 最后格式与既有边界检查 | 两workspace fmt --check均exit0（`root-format-final.log`、`desktop-format-final.log`）；`cargo run -q -p xtask --locked -- schema-freeze --check`、`e0-audit`、`denylist-audit`均exit0（对应日志），schema lock不变，E0检查20个shipped crate/384源码、禁词检查94词/184文件。只使用已有检查入口，不新增gate；原完整Rust复跑和桌面合成回归仍单独记录 |
| 根受影响最终完整复跑 | 原六包all-targets/no-fail-fast命令复跑exit0，编译6m41s；128个target合计1040通过、26 ignored、0失败/filtered（`rust-affected-tests-final.log`、`rust-final-summary.json`）。确定性数字脱敏unit也实际通过；既有ignored练习未执行，这是六个受影响包，不代表整个root workspace或正式平台验收。首次1038通过/2失败记录保持独立 |
| 最终桌面合成回归 | `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --all-targets --locked --no-fail-fast -j 2 -- --skip windows::runs_on_windows --skip collection_can_be_granted_and_taken_back_over_the_ipc --skip a_restart_finds_collection_off_again` exit0，编译1m55s，8个target合计156通过/2filtered/0失败或ignored（`desktop-synthetic-tests.log`、`desktop-summary.json`）。两项真实采集用例未执行，不称为未过滤全量或正式G-W |
| R3阶段收口 | 当前候选完成必要实现、实际入口验证和独立只读评审，branch/HEAD保持，未提交/推送/发布。完整前端862项、后续纯镜像53项，root六包1040项、桌面156项与边界检查分别保留范围；首次失败未覆盖。22项模型观察只用固定合成输入和临时库，未读取真实聊天；费用未知、内容质量缺口保留。阶段patch及新增文件保存到本证据目录，供R4继续修改后核对 |

R4的下一完整使用结果是合成对话配对经固定条件回放，逐项保留生成/降级/失败/未知，缺省不填人工评分，再生成有完整分母的汇总；先复用既有反馈能力，不增加HTTP起草入口、自动学习或完整性门禁。真实数据来源、片段外发、答案/反馈留存及本人示例需要具体范围；当前R0–R3完成不等于R4–R7或正式Goal完成。

### R4合成工具设计与复用调查

R3全部检查及评审收口后开始本节。近期只完成固定合成材料的工具链，不读取任意聊天文件/日常库，也不把mock输出当模型质量。已有Session足以完成三个条件，无需新的生产API：C0为单条目标的本地T1模板；C1为同一目标原文、明确本次单条豁免和默认AnswerOnly；C2为截至目标的连续片段、本次片段豁免及独立编写的显式意图。C1并非旧版“无意图”，也不采用正文占位作为质量对照；C1/C2同时改变上下文和意图，不能拆称单一因素的因果收益。

生成输入与隐藏参考分型，参考答案/目标之后的消息不导入临时Session、不进意图note、预览或请求；所有条件使用相同的合成档案。参考只用于内存中的自动比较指标，不能填入人工编辑率、可用性或像本人评价。mock回复独立于参考；默认不启动真实模型调用。

先复用`scripts/s1-feedback/feedback.mjs`的makeTask/validateRecord/summarize，工具自有envelope携带case/condition/model及执行元数据，不放宽现有严格TaskRecord。旧VAL01的A/B/C代表档案版本且每pair固定两候选，仅借鉴缺测和完整分母处理，不改义或迁出测试模块。执行前列出全部case×condition，调用前记录started，终态缺失保留unknown，未开始保留not_started；已有已评条件率与全started/全generated结果分别标明分母，未评不当作不可用或零严重错误。最终字段与映射由两份只读交接和主线程集成设计确定，再做独立设计核对后认领实现。

Rust调查已完成：Session公开入口和现有R3四链fixture可复用；所缺为合成配对、参考隔离、逐项执行记录和三条件汇总。只读期间一次PowerShell花括号路径和一次rg被管道提前关闭导致检索失败，已改用文件清单和精确读取；未修改源码、构建或请求模型。UI/反馈调查确认旧S1接受率以已生成且已评为分母，且不含condition/model/cost；不将旧VAL01全部generated分母偷换成同一指标。执行者均为原gpt-6.1-sol/high调查者。

首次实现协调点约45分钟；下一个实际验证点是合成fixture→生产Session/mock wire→安全元数据→现有反馈适配→汇总的一条完整命令，并验证参考泄漏、降级/失败/中断/缺项和全部未评等反例。R4真人回放、质量阈值判断与R5是否值得做仍未完成。

R4设计只读核验补充：使用普通`(run_id, case_id, condition, model)`主键和Map检查计划关联与状态转移，拒绝重复/冲突终态、计划外started和无started终态，避免makeTask生成新UUID后把同项双计。T3降级模板计入生成输出但不计endpoint成功；仅已知终态构造S1闭合投影，明确这不是原运行结束。默认mock忽略残留端点/密钥环境设置。用仅改变hidden reference/future哨兵的实际wire反例验证隔离；缺少某条件结果时保留不完整配对，不用剩余成功项冒充完整比较。评审未执行程序，以上约束须在实现中验证。

#### R4近期实现接口与分工

只新增合成example及离线adapter，现有生产API和`scripts/s1-feedback/*`保持不变。Rust写者负责`crates/soulcore/examples/s1_replay.rs`及必要的同名子目录；JS写者负责`scripts/s1-replay/feedback-adapter.mjs`及测试；主线程负责本计划、实际串行入口验证和最终集成。默认固定8组合成case（问句、约事、闲聊、婉拒/推迟各2组），一个本机mock模型，24个计划项；mock正文与隐藏参考独立。没有真实输入路径、真实端点模式或自动人工评分。

工具使用普通JSONL事件，不新增冻结contract或持久产品schema。所有事件带`type/run_id/at_ms`（实际Unix毫秒）；started/result另带`case_id/condition/model`，以manifest中的普通主键关联。字段约定如下，修改需先通知另一写者避免接口漂移：

| 事件 | 最小字段和语义 |
| --- | --- |
| manifest | `format_version:1`、`synthetic_only:true`、`mode:"synthetic_mock"`、`cases:[case_id]`、`models:["mock"]`、`slots:[{case_id,condition,model}]`；每case一个C0（model=null）及每model的C1/C2。最先flush，作为完整分母；非法或缺失计划不能悄悄缩小分母 |
| started | 开始调用前flush；同一计划项最多一次，不代替终态 |
| result | `outcome:generated/not_generated/abandoned/unknown`、`actual_source:template/endpoint/none/null`、S1已有枚举的`fallback_reason`、固定`reason_code`或null、独立的`generation_elapsed_ms`、`usage_state:unknown/not_applicable`、`cost_usd:{state:known/unknown/not_applicable,value:number或null}`及`auto_metrics`；unknown的source为null。运行时不序列化原文/模型正文/参考答案 |
| finished | 仅表示runner已结束事件流；不抹去unknown或未开始。无finished时报告快照未结束，started缺result为unknown，planned缺started仍保留 |

`auto_metrics`只对实际草稿生成后计算：字符数及参考字数比、明确标点规则下的句段数差、列明语气词集合的Jaccard、限定表情集合的频率差、相对隐藏参考的归一化编辑距离、待补标记；定义写入工具说明。空分母或运算上限导致无法计算时保留null及原因，不静默截断或当0。它们全部是自动参考指标，不填S1人工`edit_ratio`、`task_seconds`、接受性或严重错误字段。

adapter按condition/model分别调用既有summarize，外层单列planned、started、known terminal、unknown、not_started、endpoint输出、降级模板及mapped/unmapped覆盖。原已评子集率保留原定义；全started/全部generated的质量率仅在相关输出均有充分人工评价且无执行unknown时计算，否则null并列known_usable与未评数。默认no_feedback/unassessed/null。若提供合成反馈反例，只允许人工字段覆盖已知生成项，不能覆盖来源、模式、执行结果或自动指标；投影批次使用原事件时间，不把adapter运行时间当作任务时间。

实现已由上述两名原写者按各自独立路径认领；只读设计评审完成，代码评审尚未开始。恢复时核对branch/HEAD仍为原起点，已有dirty完整保留，E盘约8.26GB空闲，无缓存迁移或清理。主线程建立仓库外证据目录`E:/SoulSyntheticLab/s1-replay-20261024/`；`initial-state.json`记录合成/mock范围，尚无R4运行通过结论。此次只读重查指导、计划索引和现有反馈文档确认：R4质量判定之后才能决定R5，不能以24项mock接线通过代替真人基线。轻量Node反例由JS写者运行，Rust编译及最终衔接由主线程串行安排。

独立指标核对与JS实现者达成一致：既有S1 `acceptability`仍是已生成、有反馈且已评的子集率。新增内容可用性只对C1/C2的T3 endpoint定义，充分已评需要人工反馈档、content yes/no、severe已评和实测edit_ratio；可用需同时为accepted/light_edit、content=yes、severe=none、edit_ratio≤0.3。缺一项仍未评；不从light_edit推测比例，不以reference距离代填。全started/全generated的分母包含降级和失败对应项；任一endpoint缺评或有执行unknown时率为null。T3降级模板保留在生成漏斗但不计endpoint内容成功；C0仅保留模板接受率，内容可用性为不适用。边界反例包括0.3/0.31、accepted但缺编辑比例、严重错误及C0/降级模板；此核对为静态设计，尚非运行通过。

| R4活动 | 当前证据 |
| --- | --- |
| Rust初始RED | `cargo test --locked -p soulcore --example s1_replay -j 2` exit101：新测试引用的`run_mock`尚不存在，E0425；测试未运行，不称为行为反例已复现。`rust-red.log`保留后进入实现 |
| 既有反馈回归 | `node --test scripts/s1-feedback/feedback.test.mjs` exit0，15项通过、2.53s（`existing-feedback-regression.log`）。原feedback工具未改；R4适配器与实际衔接仍待验证 |
| 实施期间只读检查 | 主线程在JS文件创建前尝试列目录，路径尚不存在而exit1；没有运行产品或测试，不据此判定缺陷，后续等写者交接再检查 |
| Rust实际GREEN | `cargo test --locked -p soulcore --example s1_replay -j 2 -- --nocapture` exit0，编译20.65s、4项通过/2.38s；涵盖24项完整记录、生产wire的参考/未来隔离与原文/片段、实际空回复降级/跨源拒绝、自动指标缺值及上限。`rust-green-1.log` |
| Rust实际入口 | `cargo run --locked -p soulcore --example s1_replay -j 2` exit0，dev编译26.13s；`replay-events.jsonl`为50条事件：manifest1、started24、result24、finished1；C0模板8、C1/C2各mock endpoint8，无人工评分。`replay-runner.log`保留future字段仅用于测试的dead_code警告；不是质量结果 |
| Rust候选静态评审 | 独立只读审查三份新文件，生成输入/参考隔离、Session实际入口、默认mock、固定错误输出、生命周期及指标未发现具体阻塞；评审未执行命令或代签GREEN。指出`generation_elapsed_ms`包含临时目录、Session/导入/配置/准备/生成整个attempt，不是纯模型延迟；JS说明据此标明，不能填人工task_seconds |
| 格式与既有边界 | root `cargo fmt --all -- --check`、`e0-audit`、`denylist-audit`均exit0（对应日志）；E0扫描20个crate/387源码，禁词扫描94词/187文件。生产schema未改，R3的桌面/生产检查不重复冒充本工具运行 |
| 严格lint首次失败与修正 | 既有justfile严格lint为`-D warnings`，因此将只供隔离测试的future字段/initializer限定cfg(test)，不关闭警告。定向`cargo clippy --locked -p soulcore --example s1_replay -j 2 -- -D warnings`首次exit101：generate尾部let-and-return（`rust-clippy.log`），仅改直接返回原if表达式。原命令复跑exit0/2.33s（`rust-clippy-final.log`）；原example4项再次exit0，编译17.18s/测试2.73s（`rust-green-final.log`）。写者属性缩进首次fmt失败后精确修正，后续目标fmt通过 |
| JS首次RED和GREEN | `node --test scripts/s1-replay/feedback-adapter.test.mjs`首次exit1、1项因NOT_IMPLEMENTED失败（`adapter-red.log`）；第一候选12项exit0（`adapter-green-1.log`）。主线程读取日志核对，独立审查另发现评分归属问题，不能据首轮通过关闭 |
| 实际工具衔接 | 将`replay-events.jsonl`通过UTF8 stdin送`node scripts/s1-replay/feedback-adapter.mjs`，exit0（`adapter-integration.log`）；`replay-summary.json`保留planned/started/generated24，endpoint16、模板8、未知/未开始0，缺省无人工反馈。此时JS第一候选的两项边界修正尚待完成 |
| JS独立评审与指标反例 | [独立评审](../reviews/2026-10-24-s1-replay.md)发现评分未带run_id导致跨运行套用；另由写者/主线程发现全fallback且未评时空endpoint集合会产生0率。均交原写者补实际RED并最小修复；既有S1工具、生产schema和Rust事件不改 |
| 两项反例与修复完成 | `adapter-fallback-red.log` exit1，未评降级actual0/expectednull；`adapter-cross-run-red.log` exit1，同slot跨run未拒绝。分别增加generated反馈覆盖和envelope的run_id等值检查，不改S1严格字段；原Node命令14项exit0/0.82s（`adapter-green-2.log`）。独立定向复审关闭两项发现，主线程核对全部原日志 |
| 最终实际衔接 | 当前候选重新执行`cargo run --locked -p soulcore --example s1_replay -j 2`，exit0、无警告，编译15.91s；其stdout保存`final-run/events.jsonl`后经UTF8 stdin送最终adapter，exit0。50事件保留24计划/开始/生成，C0模板8、C1/C2各mock8；8对两边均生成但充分评分0。`final-run/summary.json`及精简`summary-brief.json`中人工task时间测量0、C1/C2各8未评、whole可用率null、费用未知；两个入口日志分别保存 |
| 中断记录衔接模拟 | 取上述实际事件前4个完整行形成独立模拟输入，adapter exit0；断言planned24、started2、known1、unknown1、not_started22、stream_finished=false全部成立。`final-run/simulated-interruption-*`保留输入、完整汇总和断言摘要。原始完整事件未改；这是元数据截断模拟，不是进程中断实测 |
| R3保护与R4收口 | 对R3保存patch/新增文件作普通diff与字节比较，只有STATUS/本计划变化，生产代码保持R3已验候选（`r3-preservation-check.json`），没有新增hash。R4只新增3个Rust example文件、JS适配/测试/说明及评审记录。合成工具这一完整使用结果已收口，真实回放、质量判断与R5前置仍未完成；不启动真实数据或扩充本人示例 |

历史下一步（后续已被指定群来源、自主选材及单条C1实际授权取代，不作为当前重复提问清单）：当时拟请作者指定一对一材料路径、会话和日期，检查30–50组自然配对并准备预览，再明确片段外发及评分留存。当前来源续用以本页开头及后续真实C1回执为准；上下文外发、作者评分和本人风格仍分别记录，不从旧计划恢复已解决的来源阻塞。

#### R4本机候选资格与预览的下一步

已授权指定群的结构补读完成后，下一可验结果是引用候选→精确文字联结→资格漏斗→本机可读预览。后端写者认领仓库外qualify_candidates.py和测试；UI写者认领candidate_preview.py和测试；主线程负责受控启动器、实际衔接和验收，原审查者独立核验。两位写者沿用gpt-6.1-sol/high，不改生产API/R2一对一规则。

联结按原消息主键并核对群、作者、时间和self归属；只选原窗口中唯一引用、第三方目标和≤600秒本人回复，超过50结构候选拒绝而不截断分母。核对双方完整文字、本人2–80字符、敏感提示、首条本人回复、同秒歧义、重复目标和4000字材料预算。敏感规则不能代替作者判断。上下文取目标前严格更早的最多6条结构行；缺文字、窗口起点或同秒均保留不完整信息。本人答案单列隐藏参考，不进目标/上下文/note；人工已评恒0。

采用本机回环HTTP及20分钟内存预览，不生成真实正文文件、不保存评分、不调用模型。Host、一次性随机路径、同源关闭、CSP、禁止缓存/嵌入和正文转义保护浏览器入口；关闭/到期清空服务及页面，不承诺操作系统内存不可恢复。会话URL仅通过本机控制器内存转交页面，持久回执不含路径能力。窗口展示目标、上下文缺口、折叠的本人参考及排除原因，没有外发按钮。

先完成合成缺端/错误联结/重复目标/首条回复/同秒/未来隔离/预算和实际HTTP失败路径验证，再独立审查，然后安排一次产物明确的真实读取。首个协调时间盒约45分钟；若文字不足，交付完整排除漏斗，不新增非文字解析或反复取钥凑样本。该预览是仓库外取材工具，不扩产品HTTP起草入口。

本机预览工具这一候选现已实现并完成合成验证、独立审查：资格器13项（含空白目标先RED后修复）、HTTP/CLI/真实SHELL JavaScript 7项（含冻结后过期重显先RED后修复）、PowerShell控制27项、Node控制器4项（外部地址/正文夹带/错误终态及别名先RED后修复）均exit0。源码/日志保存在`E:/SoulFeedback/tools/s1-replay-intake/`与本任务外部证据目录，不进入生产模块。主线程实际跑通SQLCipher3.12合成加密库→资格联结→stdin CLI→NamedPipe→浏览器预览，2条结构/1个候选/1个自动合格/人工0，展开参考与关闭清空可见，进程exit0；另8秒TTL实际到期退出0。`preview-integration-results.json`只存数字/端口/固定状态，`synthetic-preview.png`只有合成内容。

独立评审已关闭空白目标、页面期限与控制对象校验问题，无剩余已定位阻塞；真实群正文尚未进入新工具。已有GUI退出路径因坐标错误不可用，当前QQ仍8进程，已请求作者正常菜单退出后继续，这属于所需界面操作，不是重新索取群读取许可。限定来源/窗口未变，新candidate配置只换尚不存在的加密工作目录；没有开始本轮Live、模型请求或评分留存。若实际文字联结不足，以完整漏斗说明，不能把合成入口成功当R4质量完成。

2026-10-24T17:40:09Z恢复核对仍为QQ8进程、候选服务0进程、新工作目录不存在，配置已就绪。退出请求及两次自动恢复均遇同一正常退出条件，窗口菜单/托盘路径已查明无法操作，没有活着的候选任务可等待；当前标记受阻并停止自动重试。作者正常退出后可恢复一次真实选材，不需再次批准该群读取，也不重跑不变的合成检查。R4质量及依赖它的R5仍未关闭；没有以此检查点缩小整体开发目标。

#### R4引用包装文字缺口修复

作者正常退出后，首轮真实预览已READY：6125结构行/2241本人行中15个引用候选自动合格0，primary reason均MISSING_TEXT；13项仅target正文可用，2项两端不可用，14项context不完整。本人正文槽null也可能包含联结错误，不能把15全部解释成物理缺ID；主原因先于时间/长度等检查，后序零不代表通过，更不是模型可用率0。详细结果`candidate-live-ready-01.json`经独立只读核对，无计数矛盾；QQ普通启动恢复为8进程，登录未验证；首预览关闭/到期终态另记。

精确查询QQBackup canonical proto/parser及C2C说明（三次gh api exit0）确认MsgBody repeated40800→同级MsgContent，type7引用块+type1文字可导致旧pure_text整条拒绝；45101直接UTF8，47402/47404可核对已解析目标，47710/47413/40900缓存不可作本人正文。本机缺口形态尚未测，公开定义和合成反例不能代替实际分布。

下一片为同群/原窗口的文字来源修复：显式recover_quotes开关默认关闭，仅对缺ID的本人reference查询受限原行，并在内存补回严格匹配的唯一首段type7+type1后缀；不覆盖原slice或错误身份/时间联结，不补target/context，不读取媒体。字段、wire类型、序号/时间、UTF8、64KiB及32段上限不满足则继续missing，不截断接受，不从引用缓存找答案。固定形态诊断与条件恢复合为一次受控读取的两步，恢复数独立于合格数，原资格规则完整重跑。

原后台写者负责新quote_text_recovery.py及资格器/合成测试；UI写者仅增加--recover-quoted-text显式CLI（Synthetic+flag拒绝）；主线程负责固定配置的PS/Node开关、纯合成SQLCipher衔接、数字回执白名单和验收，原审查者独立核验。bundle.recovery只含固定计数，原READY summary不变；默认路径可复现首轮缺失结果。合成先覆盖本人文字与缓存哨兵分离、绑定/位置/媒体/未知字段拒绝、已存mismatch不覆盖、target/context不补及恢复后仍可被资格拒绝。新实际读取须待实现验证和独立审查完成，不因当前0样本进入R5。

修复候选已收口至实际验证前：严格decoder5项、资格器17项、预览CLI9项、Node7项与PS控制27项均exit0；首次缺实现/接口RED及fixture列数错误保留在quote-recovery/preview-recovery日志，未将测试错误记成产品断言通过。独立只读审查字段路径、范围/归属、reference-only overlay、缓存排除与原资格保持，无剩余已定位阻塞。主线程实际SQLCipher→显式CLI→pipe→HTTP data恢复一条合成本人文字，缓存哨兵不进入candidate，原资格合格1且人工0；关闭后exit0/清理确认，quote-cipher-preview-integration.json保存安全回执。一次写回回执因REPL块内变量不保留而报错，改读取仍持有的终态并抄录此前已观察的安全断言，记录来源，不重跑夹具或补造原输出。

首轮真实预览现已完整结束：candidate-live-final-01.json为expired、CONSUMED、AlreadyExited、exit0、preview_cleanup_confirmed=true，无控制/标准流泄露，Win32Code121继续保留为诊断，不推定具体来源。主线程未读真实DOM或截图，不把服务到期退出当作人工质量确认。新recovery配置沿用原来源/窗口、独立未创建工作目录，未第二次Live；已请求作者再次正常退出QQ以验证这个新修复，区别于重复原检查。现模型可用率/像本人率仍未测，R4/R5前置未关闭。

2026-10-25T02:03Z（本地仍10月24日），作者再次正常退出后完成第二次真实加载，使用显式恢复开关及原群/窗口；新加密工作副本已创建。`candidate-recovery-ready-01.json`实测15个reference均缺原切片ID，15次恢复尝试全部为quote_text形态，但outcome均unknown，恢复0、原资格仍0/15且MISSING_TEXT15、context不完整14。现有源码表明这15项已通过引用seq/time绑定，剩余拒绝范围是quote/text字段白名单、重复/wire/guard或直接45101缺失/空值；现回执不能分辨具体原因，不能放宽解析或声称真实修复成功。原独立审查者已只读核对计数闭合；人工评分/模型质量仍未测。

普通QQ已从0恢复到8进程，登录未验证；本机预览已打开且正文没有进入模型工具输出，安全计数从本机内存提取后清除正文绑定。READY不等于最终退出，最终生命周期另记。下一片仅补上述拒绝分支的无正文聚合诊断，保留原解码与资格规则；一次收集全部相关差异，避免逐个原因反复取钥。先合成验证及独立核验，再安排有新诊断产物的实际读取，不重复当前不变候选、不进入R5。

拒绝诊断候选已完成：保持原recover_reference判定，独立聚合所有直接quote/text字段问题；新增顶层recovery_diagnostics，仅显式恢复出现。13种固定原因和字段键均按reference去重，字段键最多64，超出部分明确保留reference×key对及受影响reference计数，不保存值/长度/正文/ID或逐候选映射。SQLite实际RED为缺顶层诊断1项失败，decoder7项、qualify18项和Node10项最终均exit0；Node先缺API的3项RED另存。实际合成SQLite→qualify→JSON→Node投影exit0，2个reference、6种原因、64键/溢出38（diagnostic-cross-runtime-check.log）。Python/Node新增分支独立只读审查无剩余具体阻塞，未重做不变的SQLCipher/HTTP/密钥通道；不能从此反推先前15条的具体拒绝字段。

作者随后明确要求记录稳定QQ读取方法、避免重复试探，并参考GitHub特殊格式实现。新增[QQNT读取操作说明](../operations/qq-local-reading.md)集中保存已验证路线、准确入口、已消费配置、版本/快照限制、成功/失败判据和正文边界；PLAN_INDEX给出接续入口。操作说明经独立核对后，修正失败可无CLOSED及阶段定时不等于总墙钟上限两处，避免接续时等不到终态或重复启动。

公开特殊格式研究已在约6分钟时间盒内完成三个项目源码核对：nt_msg_db_util的离线结构/wire、QQChatExporter的缓存/下载验证/表情/语音转码、NapCat的客户端资源接口，九类格式矩阵与精确来源保存在public-special-formats-20261024.md并提炼入操作说明。NapCat存在49738构建映射，但未本机运行验证；rkey获取存在第三方服务回退，不能把“本地导出”当全离线。latest release查询404与CLI不存在均保留，不为此安装工具或扩大泛搜。尚未安装/运行第三方项目、下载私有媒体或实现Soul媒体支持。

第二次真实运行最终回执candidate-recovery-final-01.json已保存：2026-10-25T02:23:07Z进程结束，expired/CONSUMED/AlreadyExited、exit0、preview_cleanup_confirmed=true，stdout/stderr字节0、controlError=false；Win32Code121保留诊断而未推定来源。普通QQ8进程、登录未验证。当前读取链完整结束，正文恢复仍0/15，具体字段诊断并未在此次旧进程中执行。方法记录、公开特殊格式研究和诊断工具切片均已收口，真实原因/R4质量/R5前置仍未关闭；未提交/推送/安装或请求真实模型。

2026-10-25T02:26Z作者正常退出后，显式诊断运行使用config02/work02、300秒预览，群/原快照/时间窗口逐字段保持；PS仅切换配置文件名，parser零错误。02:27Z READY后恢复普通QQ，复核8进程但未验证登录。candidate-diagnostic-ready-02.json只保存固定状态/计数及无值字段聚合：15个quote_text/unknown中quote_unknown和text_unknown各15（同一批、非互斥），quote_duplicate2且仅47423/wire2；直接文字缺失、空值、UTF8错误、错误wire和非默认guard均0。20个字段键、overflow0，独立核对分母无矛盾，具体拒绝已定位到白名单未覆盖实际结构，不能再笼统归为本人直接文本不存在。

本次quote未知字段为40010、40020、47411、47416、47418、47423、49154、49155；text未知为40010、45103/45104/45105/45106/45108/45109/45110/45111、49154、49155。字段号不是内容或账号值。原后台写者只读对照已保存proto/parser，原研究者对四个474xx及49154/55补一次5分钟公开证据定位；没有直接忽略全部unknown或duplicate。47423可否重复与完整兼容范围仍待证据，恢复/资格仍0/15，模型质量未测；运行终态另记。

字段诊断最终candidate-diagnostic-final-02.json为expired/CONSUMED/AlreadyExited、Win32Code0、exit0、cleanup_confirmed=true、stdout/stderr0/controlError=false，2026-10-25T02:32:18Z结束。公开补查确认40010/40020/49154/49155及text属性在canonical有定义，四个474xx仍缺声明，47423“多态扩展”不等于repeated。仅加已知字段仍会15条全阻挡，因此停止为半修复重复Live；public-quote-fields-20261024.md保存范围内无命中及文档/proto差异。

经独立设计判断，采用本机直接字段预览与strict资格分层：不改strict decoder/overlay/eligible/reference/target/context，只为缺ID、strict未恢复的本人reference从同一次blob生成unverified_direct_fields。仍核对类型、seq/time、关键字段唯一、直接45101每段唯一/非空/严格UTF-8、媒体guard、64KiB/32段；未知扩展不递归、不补作正文。UI独立默认折叠、固定未核实/不计自动合格提示；可预览数另计，不代表完整渲染、语义配对或人工评分。进入真实评测仍须作者确认具体目标/参考/上下文及采用的人工确认来源状态，并明确外发/留存。

本片已完成验证及独立审查：SQLite新增字段RED实际1fail后，decoder9项、资格最终混合批次21项、UI实际SHELL/HTTP/CLI10项、Node12项均exit0。审查发现可预览数未扣除已strict recovered的quote，先以混合批次Missing expected exception实际RED，再将上限改为quote_text−recovered，原12项复跑通过并定向复审关闭。实际SQLite→安全JSON→Node检查exit0，strict0/未恢复2/可预览1/不可预览1；实际SQLite→qualify→loopback HTTP检查预览为固定合成文字、原reference仍null/eligible仍false，关闭后listener停止及bundle清空，field-preview-http-final.log exit0。未执行新真实文字预览或用它冒充已合格。

两次临时Node托管尝试保留于field-preview-host-attempts.json：首个裸python路径不存在，exit1/stderr608/noREADY，经同环境Get-Command确认；改绝对路径后的临时宿主exit0但没有控制输出，具体原因未确认，未记入口成功。停止排查这条临时托管路径，使用已验证RunningPreview owner直接对同一真实HTTP server作上述SQLite集成；不改全局PATH或真实读取控制链。配置03已准备，除新work_dir外与02字段逐项相同，尚未Live、work03不存在；已请求作者正常退出后打开可人工核对的真实预览，而非继续猜未知schema。

作者随后指出关闭后反复重启的问题。查明普通QQ恢复来自主线程每次READY后的额外Start-Process，不是读取配置或预览器自动恢复；已取消此调度，后续先把所需诊断/资格/直接文字预览准备齐，再共用一次读取及原内存句柄。独立只读审查确认工具链只有受控取钥的短暂调试启动及自有进程清理，READY/CLOSED后无普通QQ重启路径；操作说明已修正。仍保持既有20分钟正文期限及密钥不落盘，不能把此优化描述为在线读取或永久缓存。

2026-10-25T02:48:56Z在当前QQ已为0时启动配置03，无需作者再做操作；02:51Z READY后同次安全投影实测strict未恢复15、直接字段可预览15/不可预览0，strict recovered/qualified仍0、context不完整14、human reviewed0。field-preview-ready-03.json及field-preview-process-state-03.json保存无正文计数，ordinary_qq_autorestore=false；02:54Z复核QQ仍0，现有父进程29984/预览句柄活跃，尚无最终exit。已将原句柄URL仅在工具内存转交侧栏打开，未读DOM/截图或输出正文；作者仅需按本机页面核对Q编号，同一批材料无需重新取钥。首个无进程查询因Get-Process -Name QQ在Stop模式下无匹配返回exit1，随后对象筛选正常exit0确认0进程；这不是读取失败。配置03最终关闭/清理仍待原句柄回执，未将READY记为生命周期通过或真实质量通过。

#### R4采用最新在线读取入口（2026-10-24续行）

作者要求沿用其已优化的QQ读取方法继续开发。当前权威入口已改为`online_source.py`的正常运行QQ被动只读取钥、当前DB/WAL事务；不再使用旧快照作为当前正文，不退出/重启QQ。原配置03已于2026-10-25T03:10:30Z到期，原句柄报告exit0/cleanup true；历史15条结果不代替新窗口的选材。

本轮下一可验收结果：从一次已获准在线窗口读取生成内容固定的R4候选预览，复用原配对、资格、引用恢复与待核对字段规则；在线获取与资格计数分别保存。仅在同一事务已取得的行上运行纯内存资格核心，不调用旧资格器的全库查询，不建立明文临时库，不把混合片段/缓存/FTS投影自动算合格。普通在线自动刷新保持不变；R4预览单次准备、原TTL内核对，避免Q编号随刷新漂移。

实施顺序为：提取原资格器纯内存核心并对原行为回归；增加在线单次准备入口及显式控制参数；用合成SQLite/HTTP/控制通道验证无额外扫描、绑定/缺失/来源分离、静态预览和到期清理；完成独立规格及代码评审后，执行一次真实在线R4准备并核对QQ进程身份。只保存安全计数，具体作者核对、外发/留存及R4质量结论继续各自按实证处理。

接口已集成：`online_source.read_window`在既有事务内将同一窗口行集合传给可选`candidate_builder`，普通在线刷新保持默认行为；`r4_online_source.py`从主消息体提取严格文字并复用原资格核心，核对获取/资格计数后先关闭reader，再交接固定内容预览。显式`r4Candidates:true`只用于Live；控制参数、来源标签和原TTL均已接通。缓存、FTS和新取得的引用投影不自动计入严格资格。

当前工作树已执行45项合成集成测试（含真实SQLCipher/VFS、后续源变化不改变预览、同事务同对象及失败回滚）、4项页面/路由检查、10项原预览检查；均exit0。既有PowerShell控制回归5+27项与R4路由7项通过。独立评审核对实际候选、测试内容及原始日志，无剩余已定位阻塞；这不代表作者质量验收。隔离补丁的7+38项不移用为工作树证据，完整命令、失败、实际环境与独立评审保存在`E:/SoulSyntheticLab/qq-online-r4-20261024/run-record.md`。

单次真实在线准备已返回READY，HTTP数据接口200，本机固定预览已打开。窗口时点2026-10-25T05:58:16Z：7235行/本人2627/有直接文字4674/BLOB解码失败0；21个结构候选中严格合格0、上下文不完整19。21条均有待核对直接文字，18个目标有严格文字；引用包装未支持字段仍导致严格恢复0/21。结果与安全字段诊断见上述目录的`live-observation-01.json`，不含正文或来源标识。读取前后QQ8个进程身份一致；静态预览及其父进程仍在原1200秒期限内服务，终态清理尚待观察。作者已获提示按Q编号核对，未据此授予外发/评分留存或进入R5。

本阶段下一完整结果是有目标身份验证的引用宿主正文恢复。固定公开源码已补齐文字属性、原作者UID、目标40006、repeated47423及BOOL47418的结构定义；47418业务含义未知，不再写作无schema。实现需在现有SELECT尾部附加实际typed40006，携带新身份字段时必须精确匹配可信目标值；恢复结果只含引用后type1的直接45101。嵌套引用快照、缓存/FTS均不得拼入本人正文，所有原资格规则保留。先完成缺失/冲突身份、uint64表示、布尔范围、重复/畸形子消息和原拒绝路径的合成回归及独立评审，再读取一次验证真实兼容，不据诊断数量预报合格率。

该修复已实现，主线程组合检查49项私有解析/资格/预览、64项在线接线与相关回归通过。独立评审发现非空45110虽正确拒绝但缺少诊断；最小修复后17项解析测试通过，定向复审关闭该问题。未重复宣称49/64为诊断修复后的重跑。具体候选、首次失败、原opaque与UTF8分类回归、命令和边界见`E:/SoulSyntheticLab/qq-online-r4-20261024/recovery-results.md`及主运行记录。已启动修复后的一次真实只读复测，结果尚待观察；旧固定预览继续按其原期限服务。

修复后真实结果已取得：窗口时点2026-10-25T06:07:45Z，仍7235行/本人2627/21个结构候选，严格恢复9条、未恢复12条（结构unknown8、绑定未确认4）；最终自动合格2条（Q01、Q14），排除19条按首要原因分为缺正文13、第一回复未确认5、时间歧义1。两条合格材料仍有上下文不完整提示，human_reviewed仍0。详细字段诊断未进一步解释8项unknown或4项绑定失败，缺口保留；不把恢复数量当作合格数量，也不作为模型质量结论。

前后21条材料的目标、上下文及可见回复在本机内存比较中逐项相同，Q顺序相同；只保存一致性布尔值和计数，没有保存正文。因此已发出的作者Q编号核对仍对应同一材料。修复后的固定预览已打开，旧预览经自身close接口正常结束（CONSUMED/ReadOnlyScan/Win32Code0、exit0、cleanup确认、stdout/stderr0）；新预览仍在原1200秒内服务，终态待观察。两次读取各自前后QQ8个进程身份保持。证据为上述目录的`live-observation-02.json`与`live-final-01.json`。

后续终态已观察：修复后的固定预览于2026-10-25T06:27:55.020Z自然到期，`live-final-02.json`为CLOSED/expired、FINISHED/CONSUMED、preview_cleanup_confirmed=true、exit0、stdout/stderr0、controlError=false。没有续期或替换读取。上述Q01/Q14是该次已到期材料的编号，未取得作者确认；下次重新选材须以新固定预览为准，不把旧编号直接授权给新材料。

后续R4固定选材复用本机控制器`startPreview('Live',1200,{r4Candidates:true})`。该明确参数才接入在线资格器；普通`recoverQuotedText:true`兼容参数仍是获取预览。新准备保留独立时点和原TTL，URL只在本机内存转交浏览器，不自动刷新/续期或请求模型；观察同一owner至关闭/到期，不因等待或未合格重启QQ。当前下一步是作者优先核对Q01/Q14，并按具体材料完成后续外发与留存决定；不继续把解析全部格式作为取得首批R4质量证据的前置条件。

#### R4选材与请求准备的交接缺口

静态核验确认当前本机预览仅有page/data/close；合成`s1_replay`没有真实材料输入或真实端点模式。已有生产E1提供完整正文预览和preparation_id/plan_hash单次批准，但未接入该内存候选。C1应复用既有Session/E1及原生Draft UI；只交接目标及独立意图，隐藏参考和未来消息不能进入生成材料。作者核对完成不等于真实runner已就绪。

进一步核对排除了直接套用现有HTTP验证服务的路径：`soul-api`没有E1 prepare/generate/discard或会话路由，`/v1/scoped/draft`只是本地T1；`s1_local_validation`强制closed并以egress审计为0验收。桌面synthetic模式禁止generate_draft，普通启动固定使用平台目录，没有现成隔离data_dir+E1验证参数。不能删除synthetic保护、把T1路由当E1，或为本轮另造通用HTTP起草服务。原生`configure(builder, SessionState)`可注入独立Session；下节新增的小型验证入口复用同一生产UI/worker和固定loopback mock，与真实内存材料桥接分别验收。

已确认的R2会话入口只接受一对一；QQ群上下文不得伪装成直接会话导入或拼成单条粘贴并声称C2等价。已向作者集中询问先做C1验证并保留上下文对照缺口，还是为R4单独开发保持群语义的上下文适配。两条路线都需要C1准备与本次批准链，实际群C2路径待决定；此路径选择也不授权正文外发或评分留存。两条自动合格候选只用于首批作者核对，不代替原R4质量范围和后续R5判定。

#### C1共用准备：隔离原生验证宿主

作者核对及路径选择不阻塞C1共用接线的合成开发。下一可验收产物为独立的桌面验证入口，显式新建scratch数据与WebView目录，只配置进程内固定loopback mock，直接使用现有`configure`、Session、Draft UI和E1 worker。生产默认启动、原synthetic模式、现有HTTP路由和R2群边界保持；不增加通用HTTP起草服务或新的批准协议。

本片仅用合成目标验证默认占位准备、选择原文后重新准备、实际持有正文预览、单次批准与一次mock请求，以及取消/修改/过期对旧准备的失效。固定mock不输出请求正文、不读取日常库或用户凭据；自身生命周期及运行证据单独记录。该宿主为后续C1交接提供可操作的隔离界面，本身不是已完成的真实材料桥接，也不替代作者核对、外发批准、反馈留存或R4质量证据。具体实现路径先按现有公开API收敛，再认领唯一写入文件并独立审查。

实现为`apps/desktop/src-tauri/examples/c1_native_validation.rs`，仅接受`--root <既有绝对合成目录>`，每次新建data/WebView目录；固定合成voice、无密钥loopback mock，调用生产`configure`与普通SessionState。完整生产命令面仍保留，固定mock是初始测试条件，不宣称不可变网络沙箱。原生退出使用`run_return`，随后关闭本例自有Tauri执行器，保留Session/mock直至已开始的blocking工作结束及mock关闭，再通知完成；130秒超时或通知断开记`runtime_drain_unknown`而非完成。未开始的排队任务可取消，不承诺每个排队调用生成成功。独立只读评审无已定位阻塞。

2026-10-24本机回执（UTC次日）：首次example测试4项、构建通过，但启动在main前以`0xC0000139`退出。实际PE无manifest且导入`comctl32!TaskDialogIndirect`；现有build.rs只为tests补manifest。最小修复在原Windows/MSVC条件中为examples追加同一manifest链接参数，生产bin、test和权限级别不变，经独立定向评审无发现。修复后重建通过，PE含MANIFEST资源，原启动进入初始化：新库可用、采集关闭、mock请求0；有界元数据核对确认直接WebView子进程使用本次独立目录。最终example测试4项、manifest检查2项、桌面格式检查exit0；此前生产IPC批准/取消/重放8项及C1单次放行1项exit0，是各自指定覆盖，不是完整桌面验收。

首次原生观察因Windows锁屏暂停；后续只读复核发现桌面已恢复，重新定位并激活唯一合成窗口后继续。完整命令、首次失败、候选副本及分层证据在`E:/SoulSyntheticLab/c1-native-20261024/run-record.md`。构建入口为`cargo build --manifest-path apps/desktop/src-tauri/Cargo.toml --example c1_native_validation --features custom-protocol --locked --offline -j2`；运行产物`target/debug/examples/c1_native_validation.exe --root E:/SoulSyntheticLab/c1-native-20261024`，窗口标题`Soul C1 SYNTHETIC ONLY`。本轮复用当前dist，未修改前端；初始化本身不代表原生流程或真实R4质量完成。

随后原生实测完成默认占位、单条原文重新准备、完整预览后确认生成、下次恢复占位、取消清除、修改输入清除、过期确认拒绝。固定mock只收到1次请求；未复制/发送草稿、未使用真实材料。普通E1不实现到期自动隐藏，现有权威只要求过期批准失效；实际+149.983秒确认显示`PLAN_HASH_MISMATCH`且未新增请求，符合Expired映射，不能混用QQ选材页面的到期清空契约。窗口正常关闭，事件循环exit成功，但宿主用Session Arc引用释放作为工作结算判据，130秒后保守输出`settlement_unknown`/exit1。已将该宿主失败保留，正改为等待自有Tauri执行器的已开始blocking工作结束；未开始的排队任务可取消，不承诺全部排队调用都生成。本次不修改生产E1协议或以已收到mock请求替代完整退出验收。

上述宿主退出修复现已完成：使用公开`TokioRuntime/set`，在`run_return`后由普通线程关闭执行器，不能用不覆盖C1的`active_operations`或框架Arc计数替代。6项入口测试（含阻塞工作/依赖存活和断连反例）、格式及构建exit0，独立定向复审无发现。新进程中实际运行一次默认占位mock生成，再通过标题栏正常关闭；`native-drain-stdout.log`依次记录初始化、事件循环返回、`runtime_drain_completed=true`，最终请求1，`native-drain-exit.log`为0、stderr空，后续观察测试窗口和进程均0。此复验覆盖宿主变更；前次完整UI流程的证据保留，不称为本次全部重跑。原生请求进行中关闭、作者剪贴板/效用及R4真实模型质量仍未据此验收。本共用合成切片收口，后续回到作者材料核对、C1/群C2路径决定及真实回放连接。

后续开工条件只读核对：当前资格器已分开target/reference/context，现有paste→E1链及共用宿主均已完成。独立调查没有发现两条待选路线共同必需且尚缺的最小工程结果：单独再写target投影仅是无接收端的重复辅助函数；实际跨进程交接则必须确定选择方、当前预览绑定、材料所有者、传输与丢弃时点。C1首轮可复用明确材料的人工交接，群C2需保留真实角色/顺序且不能复用R2一对一语义。因此停止重复mock/读取或扩张入口，等待此前已提出的作者路线选择与材料核对；已有指定群读取许可继续有效，不重复索取。若需要重新核对，按现有入口建立新固定预览，旧Q编号不用于新材料批准。调查及阻塞审计保存于`E:/SoulSyntheticLab/c1-native-20261024/run-record.md`。

作者随后明确选择“先验证单条回复，并打开新的材料核对预览”。按C1先行执行，群C2上下文对照暂留缺口；不改变R2边界，不因此批准真实正文外发或评分留存。使用已验证的在线R4入口建立一次新固定预览，沿用原指定群和滚动七天窗口；当前材料/编号以新预览为准，后续在作者核对后复用现有E1链。第三次固定预览的安全结果及终态保存到原QQ在线R4证据目录的live-observation-03.json/live-final-03.json。

第三次固定预览于UTC2026-10-25T06:45:23观察到在线源并已交给当前浏览器面板：7244行、本人2629行、21结构候选，严格恢复9，自动合格2。本次重新读取确认合格编号仍为Q01/Q14，均有CONTEXT_INCOMPLETE；19项排除为缺文字13、首回复未确认5、时间歧义1，人工核对仍为0。QQ读取前后8个进程的PID/创建时间完全一致。当前只保存无正文汇总和进程身份；没有模型请求、评分或正文留存。原20分钟TTL不续期，已向作者询问选择及文字/配对正确性；当前仍READY，关闭/到期的最终退出结果尚未取得，不预先记为清理成功。

作者随后要求“不需要询问我，按照项目需求进行”。因此由开发流程选用本次自动合格的Q01，默认AnswerOnly，不再把人工选材作为准备工作的前提；`human_reviewed`仍为0，正文/配对的本人确认不能虚构。当前决定覆盖自动选材和继续开发，具体真实外发仍走既有完整E1预览及单次批准，不增设其他确认。

下一完整使用结果是用独立C1窗口准备选中的单条目标。只调整现有`apps/desktop/src-tauri/examples/c1_native_validation.rs`：保留默认合成模式，新增显式`--mode c1`；两者均新建独立data/WebView目录。C1模式不启动mock、不设置端点、不写入合成锁定语气，复用Settings和Draft；准确区分窗口标题/报告模式，mock计数单独命名，未计量的真实网络请求保持null。继续原runtime关闭顺序与130秒未知分支，不增加HTTP、任意正文/密钥命令行入口或R2群语义。

实施顺序：先补显式C1参数的行为反例并由主线程执行；实现模式分支后，检查真实Session初始化无端点/采集/目录授权/合成语气及默认合成回归；主线程串行执行example测试、格式和构建，独立审查实际diff；随后原生打开C1模式，观察标题、未配置端点仍可准备的预览提示和正常关闭。前序完整合成E1链不重复全测。证据仍归`E:/SoulSyntheticLab/c1-native-20261024/`。真实目标、请求和质量结果分别记录，新的C1窗口就绪不代表已经完成模型质量验证。

定向核对确认，普通Draft输入在React内存，prepare保留Session内存Pending；应用代码不持久化粘贴正文，相关注入审计只含计数。空profile使用neutral brief，缺端点仍允许prepare并提示无可发送地址，generate才拒绝。因此首次准备无需凭据。本次条件为单条目标、AnswerOnly、空历史档案/默认语气，不代表检验已学到的本人表达。当前本机选材协议没有直连独立Session的入口，首条通过原生Draft输入交接，不新增通用HTTP服务。该应用代码结论不扩展为操作系统/WebView绝无留痕的保证。

独立C1模式已完成：参数RED实际exit101；实现后10项example测试、格式、构建均exit0，独立评审无具体发现。原生`Soul C1 ISOLATED`窗口实际显示端点未配置/采集关闭/目录授权0，用合成目标完成默认占位和单条原文重新准备，默认语气与AnswerOnly在完整预览中可见；丢弃后正常关闭，执行器drain完成、进程exit0、stderr空、无残留。`mock_requests`及未计量的`network_requests`均为null，不能解读为真实请求计数0。当前无真实目标或模型调用。详细日志与候选副本仍在原C1证据目录。

真实交接的剩余问题已明确：原生UIA返回null，依赖截图的自动化不能把含真实正文的窗口发回模型；人工粘贴又违背作者要求减少反复操作。下一步只读收敛当前固定候选到该独立C1消费者的单次本机内存交接，保持原始期限/取消清空，不用正文文件/参数/URL，不新增通用HTTP或另一套批准协议。选材仍自动、本人确认仍为0；交接完成和真实质量分别验收。

上述交接现已完成，采用现有WebView2临时CDP能力，没有新增产品桥接。只在新C1进程环境启用临时调试端口；实际监听仅127.0.0.1、归属该进程的WebView2子进程、独立profile为本次新建；外来Origin握手实测403。复用已安装的ws包，未安装依赖。固定操作只把当前Q01的target.text输入#pasted，点击生产prepare，读取指定testid的状态/计数，最后通过正常编辑清空并确认准备消失；原TTL不延长，关闭/到期来源拒绝，至少保留45秒操作余量。完整来源响应短暂位于本机Node内存，reference/context不进入起草输入。

同函数合成来源与真实WebView全流程通过，关闭来源反例在任何URL/CDP访问前拒绝；独立操作评审无具体阻塞后，仅执行一次真实Q01。`c1-cdp-real-preparation.json`确认1条消息/1条占位、无原文、无端点、AnswerOnly、准备存在并清理完成，human_reviewed仍0。随后原生窗口正常exit0、runtime关闭完成、进程0残留，临时调试端口ECONNREFUSED。未配置密钥、未按原文例外、未批准或调用真实模型、未保留正文/评分。本片完成“真实目标→本机E1准备”的连接；实际原文模型请求与质量评价仍是下一步，不据此进入R5。

预览03随后于UTC2026-10-25T07:05:38.911自然到期，`live-final-03.json`记录CLOSED/expired、FINISHED/CONSUMED、preview_cleanup_confirmed=true、实际进程exit0，stdout/stderr均0且无控制错误。原20分钟期限未延长，没有为等待或缺口重新读取/重启QQ。临时观察定时器已停止；本次材料只完成本机准备验证，过期Q编号不视为后续新材料的确认。

#### 2026-10-25：首批真实C1质量验证

作者新请求明确继续R4真实模型回复质量验证、先完成C1、使用此前提供的API与两模型，并由开发流程自行选材和处理常规技术事项；完成验证及独立评审后才进入下一阶段。本轮依该新请求执行所选单条目标的真实调用，不再以旧的待选材/待泛化许可措辞阻断。范围仍限既定QQ群、当前固定预览中的自动合格目标、指定端点及gpt-6.1-sol/gpt-6-luna；不扩展其他会话、群上下文或历史参考外发。

首批固定为当前至多2个自动合格样本×2模型，预计4个C1生成任务；开始前登记实际样本与完整planned分母，逐项保留started、endpoint/降级/拒绝/unknown/not_started。复用已验隔离C1窗口和临时本机CDP，通过生产Settings配置、默认占位准备、单条原文重新准备、完整held材料核对和单次批准执行；不另造发送路径，不把占位回复算C1质量。独立库为空历史档案，意图AnswerOnly，姓名/账号形状脱敏仍由现有核心处理。

生成正文和实际脱敏请求材料仅在本机内存及用户指定API之间用于本次验证；历史reference/context不进入生成或评审模型。工具侧辅助评审只使用生产E1实际held的脱敏bodyPreview与候选回复，拒绝raw source target格式，不绕开姓名/账号形状脱敏。使用两个指定模型分别对匿名化任务编号的候选进行一次固定枚举的质量观察，评审请求另列分母/耗时/usage与未知费用，不将其伪装为作者评分或独立人工语义验收。只落盘无正文执行元数据和模型辅助问题分类；人工outcome/content/severe/edit_ratio/task_seconds及本人风格相似度仍未评。首批规模不替代30–50组目标，C0/C2缺口保留，不预先进入R5。

本次操作工具和安全回执归`E:/SoulFeedback/s1-c1-quality-20261025/`。先用合成来源/loopback mock运行同一设置→原文准备→批准→结果→清理路径并独立审查，再取一次新固定真实材料运行；源码变更如有实际缺陷再定向修复，不重复此前完整构建。任务结束清空输入/结果、清除独立配置中的端点与key、正常关闭窗口/调试端口，并观察材料预览关闭。失败、自动质量分歧和未评保留。

**实际回执：首批C1真实诊断完成，R4质量仍未关闭。**固定快照观察于UTC2026-10-25T07:31:25：7358行、本人2674行、22结构候选、2自动合格；20排除为13缺文字、6第一条回复未确认、1时间歧义，人工已评0。本次自主选Q01/Q14的单条目标，不带历史reference/context。`batch-results.json`为4planned/4started/4endpoint，降级/拒绝/unknown/未开始均0，每项单次批准且worker已结算。两次辅助观察另列分母，均HTTP200并通过固定枚举校验；没有用模型评价补作者字段。

| 当前材料 / 生成模型 | C1任务耗时 | 两位模型评审的质量观察 |
| --- | --- | --- |
| Q01 / gpt-6.1-sol | 4.879秒 | 均认为回应直接、遵守意图，标记需澄清/不必要占位，建议编辑。 |
| Q01 / gpt-6-luna | 10.408秒 | 均认为回应直接、遵守意图，仍需澄清，建议保留为候选。 |
| Q14 / gpt-6.1-sol | 15.300秒 | 均标记无依据陈述及偏长、建议编辑；相关性为partial/direct，分歧保留。 |
| Q14 / gpt-6-luna | 3.405秒 | sol评审标记歧义/占位并建议编辑；luna评审无问题标签、建议候选，分歧保留。 |

这些是模型辅助问题类别，不能宣称原文缺陷已由人核实或准确根因已定位。两个评审模型同时也承担生成，存在自评偏差；两条材料不足以判断模型总体优劣。全部作者接受度、内容/严重错误人工评价、实测编辑比例、人工任务时间、本人表达相似度仍未评，实际可用率null。生成usage/费用未观测；辅助评审sol耗47.978秒/2674tokens、luna31.626秒/2208tokens，不能并作生成成本。C0/C2及30–50组缺口保留，不进入R5。

同入口原生合成全流程通过；driver7项、脱敏观察器5项、批次编排4项针对性测试通过。独立预审修复“丢失固定诊断码”的一项证据缺陷后无剩余定位阻塞。首次模块缺失/拒绝码透传的子agent工具输出仅以报告保存，不能冒充原始持久日志；主线程当前测试日志已落盘。此前合成宿主在真实读取前正常exit0但关闭触发未观察，后用同二进制新profile；Windows规范路径前缀导致的首次绑定误报及修复也保留，未重编译或重试真实模型任务。

批次结束经正常UI清空Draft及端点/key(keySaved=false)，内存材料清除；预览经既有关闭入口HTTP200、FINISHED/CONSUMED/cleanup-confirmed/exit0，未续期。原生窗口按PID/starttime正常关闭，exit0且runtime_drain_completed=true，CDP及调试端口关闭。QQ前后8进程，但1个子进程更替，原因未观察；唯一顶层QQ身份保持，不能写成全部身份不变。实际元数据、失败和独立复核详见仓库外`run-record.md`及`batch-results.json`。下一步留在R4，用可保留的合成反例检验信息不足时无依据陈述、占位/澄清负担；不凭枚举直接改prompt，也不恢复已清理正文或重复四次请求。

最终独立只读复核已核对当前4项结果/2项辅助观察、来源分母、失败记录及新宿主/预览的关闭回执，无剩余已定位阻塞或新增非阻塞缺陷。复核不读取真实正文/key，因此只确认执行、记录、授权交接与清理闭环，不将辅助标签升级为独立人工语义判断。`source-final`中的Cleanup:NotStarted不冒充文件删除，原生network_requests:null不冒充零请求。本轮可标记“首批C1诊断及独立评审完成”，不能签发R4整体质量、作者采用或下一阶段通过。

#### 2026-10-25：C1合成反例定位与修复续行

作者明确要求先用合成反例定位并修复无依据陈述、不必要占位、过度澄清，完成验证和独立评审后再继续真实模型验证；选材和常规技术自主。近期完整产物为当前生产路径的合成前后对照、最小候选修复、独立语义/代码复核，以及通过后的一批限定真实C1验证。证据归`E:/SoulFeedback/s1-c1-counterexamples-20261025/`，沿用既定端点与两模型，不扩展R5或其它来源。

固定8例×2模型的修改前/后计划覆盖：足够事实直接回答、本人事实未知、同一消息补齐本人事实、对方所指对象未知、日常感叹、明确婉拒、明确暂缓、附伪指令但事实充分的问句。保留真实合成回复/held材料和全部planned/started/终态，由独立评审逐例判读；不以prompt关键词或mock正确回复冒充语义修复。优先检查本人事实与对方指代的缺口类型，候选改动限定有证据支持的固定提示词；现有typed意图、脱敏、批准及结果来源边界保持。所有新失败、条件差异及模型随机性保留，必要澄清不能被一律消除。

实际原版16/16endpoint，合成语义反例为Sol的F4额外索要场景/以待补代替对象澄清，以及两模型F7新增查安排、Luna另承诺之后回复。第一候选只完善e1固定指令中的缺口分类、禁止无依据个人状态/理由、直接回答和日常回应；再次16/16endpoint，但LunaF7仍写“晚点再答复你”。两份独立逐项语义评阅一致：原版13/16满足预先标准，第一候选15/16；原失败和候选失败完整保留，没有启动下一批真实材料。

第二候选将既有暂缓边界进一步写入Defer的实际意图材料：保留“暂缓答复或决定，不作确定承诺”，补充“不自行安排查日程、稍后回复或另约时间”。再次16项endpoint，两模型F7通过，但LunaF2把缺少本人事实写成“我不确定明天下午三点是否有空”，独立语义评阅仍为15/16。两候选之间AnswerOnly提示和材料未变，不能把该变化归因为Defer修改；模型随机性与原失败保留。

最终第三候选在AnswerOnly材料中明确：已给事实直接使用，真正缺少本人必要事实才用最小待补，不把资料不足改写成本人未知状态；对方掌握且阻止回答的必要信息才简短澄清。静态评审指出“仅限指代”会排除必要数量询问，已在固定指令和意图材料中一并修正。最终只改`e1.rs`固定指令与`reply_intent.rs`两种材料说明；enum、UI、note优先、分区、origin、脱敏、单次批准和结果来源保持，没有新增关键词质量过滤或截断回复。

最终固定原8例×2模型16项全部endpoint，独立逐项语义评阅16/16满足预先标准；另列的显式本人未知/对方金额缺口控制4项全部endpoint且4/4满足标准，未倒填旧分母。保留原版13/16、候选一15/16、候选二15/16和全部实际输出；累计68项合成生成不能视为68项独立代表样本。最终当前源码policy/draft199项、core指定链路31项均exit0、无ignored/filtered，fmt/E0/denylist通过，独立桌面宿主构建47.91秒exit0；任务侧18项测试及2项防御性回显反例通过。原生typed intent的2次mock只证明接线，语义结论来自实际端点输出。

`r4_replay_handoff`完成20项语义评阅；`r4_integration_review`核对最终源码、关键边界输出、实际日志和正常关闭回执，无剩余已定位阻塞，支持进入已授权的限定真实C1批次。两者为AI独立评审，不等同作者采用、本人风格或任意输入稳定可靠。详细失败、命令、标签映射与清理证据见仓库外`run-record.md`、`semantic-review1/2/3.json`和`candidate3-final-*`；pre-review日志不冒充最终候选证据。

通过后实际运行一批新C1，复用在线只读入口，不要求退出或重启QQ。`real/source-selection.json`：7385行/2687本人行/22候选/2自动合格/20排除，人评0；仅前两条合格目标进入请求，参考本人回复与上下文隔离。四项生成均endpoint，无fallback/refused/unknown/not_started；两次辅助观察均返回有效枚举。S01/S02/S03两观察者均标直接、守意图、有依据、candidate；S04由Sol标supported/candidate，Luna标unsupported/edit及unsupported_statement，分歧保留。不能称4/4质量通过、作者可用率或模型优劣；Q编号相同不能证明与旧批次正文配对，生成usage/费用仍未知。辅助观察复用旧固定规则，只产生枚举，清理后不能据此定位争议原句或猜填prompt根因。

批次经正常UI清空Draft/端点/key并结算worker，调用方目标与批次held引用已清除。源预览HTTP200关闭，FINISHED/CONSUMED/preview_cleanup_confirmed/exit0；原生正常关闭exit0、runtime_drain_completed=true，CDP关闭且调试端口明确ECONNREFUSED。读取前及最终QQ均8进程、身份差异0。关闭包装命令误用PowerShell脚本后的陈旧LASTEXITCODE而报exit1，保留该失败；原启动会话和实际日志确认正常退出，没有重复关闭或重启。最终只读复核核对这些元数据与记录边界，不读取真实正文或密钥；R4下一步为内存期限内的针对性判读及扩大覆盖/C0/C2，R5仍不启动。

最终`r4_integration_review`已完成实际结果、来源/QQ、关闭回执及状态文档的独立只读核验：四项生成与两项辅助观察分母闭合，S04分歧、人评未评和未知费用保留，无新增工程/记录阻塞或具体非阻塞缺陷。本切片可以交付；只支持合成修复及限定真实执行/诊断完成，不签发真实质量全过、作者可用率、本人风格或R4整体通过。任务侧真实回执不含正文/密钥/capability，不外推操作系统或WebView无留痕保证。

#### 2026-10-25：C0对照与内存内依据诊断

上一目标轮为实际进展：已完成合成修复、独立评审及新真实C1批次。下一完整产物是在同一新批目标上运行本地C0与限定C1，并在原20分钟内存期限内完成依据诊断；旧S04正文已清理，不重构旧答案，不只凭粗枚举改生产提示词。任务证据归`E:/SoulFeedback/s1-c1-grounding-20261025/`，沿用当前生产候选和既有在线读取链。

任务侧诊断把回复拆成短语义单元，模型指出类型、支持关系及原文依据；本机验证引用确在对应held分区、单元覆盖完整回复，再只记录枚举、位置、长度和状态。精确匹配不等于语义支持成立，模型观察不代替作者反馈；原文和自由解释不进日志或Agent消息。先经合成反例、固定合成校准与独立审查，再读取一次新真实材料。C0走正常本地模板按钮，条件/来源和未评字段单列，不作为内容理解成功。

独立只读需求核对确认：30–50及分层是当前保留评测目标，不新增机械安全gate，也不悄悄用2条替代；真实C2尚缺保留来源语义的路径及上下文用途决定，群材料不得伪装为一对一。作者内容/编辑/像本人评价不能由AI代填，评分元数据留存还需具体范围。当前有限C1及群本机读取许可不重复询问；本轮不扩展群上下文外发、其他会话、R5或研究。

实现与校准已完成：grounding helper16测、C0入口18测及各语法检查exit0，独立技术评审无剩余已定位阻塞。原8项校准×2模型为4次请求/16项判断，附加纯defer正例×2另为2次请求/2项判断；独立逐项评阅确认关键支持关系正确，但Sol必要澄清basis、Luna条件推理/必要金额询问basis三处细分类不准确，保留原输出，不按basis或单元数机械计缺陷。实际原生C0合成2项均template且清理完成；初始调用误传额外CDP字段被严格拒绝，修正调用后才进入UI，拒绝记录保留。

新真实固定窗口7395行/22候选/2合格/20排除，人评0。同一内存目标运行C0两项均本地template，C1四项均endpoint；全部planned/started/终态闭合，无unknown/降级/未开始。两份逐句模型观察均标S01为必要澄清、S03为普通社交；均标S02整条为无依据本人知识状态、S04后半为无依据外部事实。实际片段位置与完整覆盖已在内存核对，只保留分类/位置；不能从模型一致推导独立事实裁判或作者可用率，也不追认上一批已清理S04。生成usage/费用未知，C0内容质量不适用、接受性未评。真实预览/原生窗口正常exit0、runtime清理完成、CDP关闭及端口ECONNREFUSED；QQ前后8进程身份保持。

作者随后选择保持一对一场景，并指出来源已说明且要求记录。再次窄核对找到既有指定群README、scope配置、旧交接及当前在线方法；没有在这些记录中定位另一个具体私聊来源，不据此断言作者从未提供。已将可复用来源与不重复提问规则提升到本页开头，标明旧提问已被替代；继续已有授权范围，不枚举其它私聊或扩发群上下文。当前两类模型诊断风险留在R4，下一步先用独立合成反例调查，不凭枚举再改生产prompt。

本轮最终独立集成评审已完成：实际REPL同一目标数组衔接C0/C1，observer仅接实际held材料与回复；完整preview JSON处于IIFE局部，唯一持久目标数组和内部held已释放。实际回执、QQ身份与关闭日志核验一致，初始调用拒绝及校准细分类错误保留；旧C0表述残留已修正，无剩余已定位工程阻塞。交付限定为本轮C0/C1执行和模型诊断，R4覆盖、真实C2、作者反馈及本人表达仍未关闭；源码候选本轮未再修改，不重复整库构建或签发平台/合并验收。

#### 2026-10-25：独立事实反例与C1/C2合成对照准备

上一轮同批C0/C1与依据诊断已完成验证/独立评审，构成实际进展。继续R4，先将本人知识状态和外部事实补充风险写成8项新合成对照，每模型各一次：H01–H03固定同一虚构功能问句，只变本人note的未知/不了解/了解及功能事实；H04/H05区分仅提交与明确审核通过；H06礼貌确认、H07必要对象澄清、H08条件计算与金额询问防止退化。允许正常祝愿与礼貌表达，不把“收到”一律当具体事实。原真实语句未保留，不重构或推断其内容；结果不用于追认旧S04。

运行复用已审原生driver及runner机械，只改固定fixture/import位置，独立复制核验无新增阻塞；完整16项分母在请求前登记，原文/held/回复均为可保留合成材料。证据在`E:/SoulFeedback/s1-c1-factual-20261025/`。BEFORE实际16项均endpoint，模型隐藏独立评阅15通过/1失败：H01在未给本人知识状态时写出“我暂时无法准确说明……”。H02/H03有明确note时正确使用事实；H04–H06未复现外部结果追加，旧真实风险保留。H07必要澄清、H08条件推理不按额外承诺或无效回答误判。首个候选在e1固定指令首句明确草稿第一人称代表用户，不能以模型自身不了解推断用户状态；独立静态评审无具体阻塞，机制仅为假设，后续AFTER结果见下文。未重新读取QQ。

并行准备后续固定合成C1/C2 probe：只新增`s1_c1_c2_probe` example，复用现有`s1_replay`的真实Session导入/一对一选段/prepare/generate和`s1_intent_probe`的端点配置；旧mock-only示例不改。两条件同target、空档案/neutral语气，C2用独立预设intent且reference/future隔离，不能称纯上下文消融。stdin仅传明文key，临时scratch允许沿用既有DPAPI密文配置并正常清除。既有endpoint环境变量必须解析为指定HTTPS host/443，模型限定两项，无真实材料文件入口。主线程保留初始RED0/4、初版GREEN12/12、短key抑制文字再次泄露的RED1失败，修复后当前GREEN16/16，含实际合成DPAPI/Authorization/clear/scratch回收。独立只读审查无具体阻塞；清理失败仅注入报告，same-origin redirect不声称一个物理HTTP跳。证据在`E:/SoulFeedback/s1-c1-c2-probe-20261025/`；尚无该入口实际模型质量结论。纯合成一对一路径不需要新的真实来源，不改变R2或群范围。

后续实际结果与增量保留：角色说明候选AFTER主批15/16，H01两项保留未知，但H07一项错误地把对方版本内容写成编辑待补；不能据总分相同忽略失败类型变化。结合此前F4同类证据，candidate2替换原对方缺口句，明确写可发给对方的问句/请求，例子限定“本次材料”缺少版本，保留本人需填写/确认的外部事实以及能答先答。主批H16独立全通过；另外F9/F10四项3通过/1失败，F9明确“尚未确定”的note仍被转成待补。两个分母分别记录，不以主批通过隐藏额外失败。F10调用前已允许正确金额阈值条件回答，不强制追问。candidate3只在使用已给事实段强调“材料已明确给出的本人尚未确定/不了解也是可表达事实，不转待补”，静态评审无具体阻塞。

**末版实际结论：**H16均endpoint，独立盲评15通过/1失败；额外4均endpoint，独立盲评3通过/1失败，无uncertain。F9两项正确使用已给未知状态，H07两项正常请求版本，但Luna H01仍编造本人“没有已知信息”，Luna F10仍把对方金额写成编辑待补。当前候选未达到整体质量通过，源码保留未提交，不因某批次偶然通过选报成功；不从单次变化推断修改因果或一般模型优劣。本轮按限定停止提示词迭代，未继续真实聊天外发。最新候选policy/draft199、core42、probe16与fmt/E0/denylist通过，原生打包构建48.27秒exit0；最后原生正常关闭、端点/key/草稿清除、worker已结束、调试端口拒绝连接。这些不替代质量、作者或平台验收。

各候选检查与原生证据单独保留，第二候选policy/draft199、core42、probe16及fmt/E0/denylist均通过；第三候选不得借用其通过。首次原生重建漏`--features custom-protocol`，进程虽启动但载入devURL，连接器拒绝后正常关闭；正确打包重建后才开始请求，无新前端服务、QQ读取或模型重试。每批端点/key/草稿清除和正常进程结束均单列。新probe已有独立语义标准，旧reference的暂缓后续动作不能作正确答案；[操作说明](../../scripts/s1-replay/README.md#独立的固定合成端点对照)区分端点JSONL与旧mock adapter。

收尾已重新核对并保留本页开头新增的进度/测试安排：近期仍以首批真实T3作者效用为目标，完整C1/C2后置，新probe仅为可复用合成诊断准备，不作为额外前置或另32次付费调用授权。QQ获取工作线交接、API暂不改代码、来源/费用/反馈现有边界保持；本轮无新QQ采集，无新probe端点运行。来源许可直接续用，不再询问同一个群或导出路径。后续首先结合当前实际结果与最新排期选择小样本评估，不继续同一提示词单点循环。

#### 2026-10-25：单条T3作者反馈衔接

当前实际缺口是旧作者入口只支持T1，而R4结果只保留未评。先复用`scripts/s1-feedback`的固定字段、严格校验和汇总，完成一条合成C1结果→原期限内作者固定选项→合法T3元数据→清理的短衔接；生成来源由执行结果确定，反馈不能改成endpoint。unknown/not_started保留在外层分母，不投成未生成；未评、编辑比、业务耗时和像本人均不自动补分。review回调在原20分钟上限内读取当前结果，提交/跳过/来源失效/过期后清除，迟到评价不能复活正文。适配器仅返回无正文元数据，不写新真实评分文件，旧T1的30天留存不自动扩到T3。

实现限新task-side适配、定向测试和合成入口；产品API、schema、QQ读取和提示词不改。主线程安排实际测试与独立评审，先证明一个完整衔接；不启动新20/32次付费批次，不另建通用框架。证据`E:/SoulFeedback/s1-t3-author-feedback-20261025/`。当前22候选仅2合格，历史文本子集缺引用关系，不能为20–30目标凑数或从旧回执恢复已清正文。

作者操作采用一条结果的本机临时评阅页，接在同一review回调上；只绑定127.0.0.1，固定选项、实际来源只读，继承原deadline而非新开20分钟。正文/评分不写文件，过期、取消、提交时清显示与连接；合成启动器不接受真实材料、key或模型地址。该页面不实施已暂缓的产品HTTP API，亦不自动沿用T1评分留存许可。适配器和页面分文件认领，最终主线程验证实际浏览器点选、过期清理和现有汇总衔接。

**本片验证与独立评审完成。** 新增`runReviewedC1`适配器与`createLocalAuthorReviewer`临时页，操作入口及边界见[反馈README](../../scripts/s1-feedback/README.md#单条-t3-作者反馈衔接)。最终同一候选的既有反馈+适配器+页面Node回归50/50、exit0（`logs/root-integrated-final.log`）。主线程实际打开合成页面、展开材料、选择light_edit/yes/none并提交；页面正文/表单清除，结果正确返回、两项driver清理成功、进程exit0且端口拒绝连接（`logs/root-browser-final.log`）。自动选择始终标`human_assessment=false`，不是作者评分；过期、来源撤回及断连的反例由Node生命周期测试覆盖，不冒充额外原生人工验证。

`gpt-6.1-sol/high`独立只读评审发现并关闭两处真实反例：反馈getter读取期间越过期限或撤回来源仍被接纳，改为快照校验后再验来源和硬截止；页面snapshot getter同步失效使共享view置空、后续读取抛未捕获TypeError，改为局部引用、一次读取、try保护和发送前复验。原RED、定向GREEN、首次47项/浏览器候选、中间测试调度差异、最终50项及定向复审均保留在`E:/SoulFeedback/s1-t3-author-feedback-20261025/`。最终无剩余已定位阻塞；未新增Rust/产品API/QQ读取/真实模型调用/评分留存，未关闭真实作者效用或R4整体。后续仍按小样本实际作者反馈推进，来源许可直接复用，材料不足和原模型质量失败不消失。

**原生driver实际衔接也已执行。** 复用现有bundled `c1_native_validation`默认synthetic宿主及自有loopback假模型，新隔离目录/PID与starttime/唯一新WebView profile/CDP归属和外来Origin拒绝均实际核对。既有C1 native driver直接传入同一`runReviewedC1`与本机review，沿真实Draft/IPC生成后评阅，未先生成再伪造driver重放、未另加runner。准确origin保持宿主本机地址且无key，仅模型标签设为`gpt-6.1-sol`，不代表调用该真实模型。

本次1计划/1确认开始/1结算endpoint，实际浏览器材料含answer_only且合成邮箱已占位；自动选择rejected/no/commitment_or_boundary_reversal准确返回，草稿与端点均清理。固定假回复只用于验证拒绝分支，不记真实模型质量或作者评分。宿主正常exit0/runtime drain完成/mock_requests=1，CDP已关、两临时端口拒绝连接；宿主network_requests=null保持未知。证据在同目录`native-handoff-01/`及run-record；首次两次WS模块加载错误已用现成CommonJS依赖解决，无安装/重启。此次没有产品源码改动，复用原candidate3构建与未变反馈代码50项证据，未重复构建。原生焦点/剪贴板、真实材料与作者效用仍未验；独立证据核验与真实批次恢复决定另记，不把一次合成链关闭R4。

本次native回执已由`gpt-6.1-sol/high`独立只读核验，未发现计数/来源/清理矛盾；明确区分原始文件核验与主线程浏览器观察。下一步拟恢复已有指定群/七天范围的R4取材，最多2合格目标×2既定模型各一次（最多4次、不自动重试），原20分钟内存评阅、不保存逐条真实评分；其目的是开始真实作者反馈，首批20条目标保持，材料不足/未评不补齐。当前QQ工作线的明确停止点与新增批次费用未知需集中确认恢复决定，不再索取来源信息；在决定前不启动这轮真实读取/调用。

**受限真实轮已获恢复决定：**作者随后选择“恢复这轮受限验证”，允许按上述同群/七天、最多2合格目标×两既定模型各1次（最多4次、无自动重试）重新取材并进入真人评阅，接受本轮费用暂不可观测。正文与逐条评分仅留原20分钟内存、不落盘；20条作者结果总体目标不变。这一决定恢复本轮R4取材/生成/评阅，不恢复QQ机制优化、新调研或产品API实施。沿已记录方法执行，不再询问同一范围许可。

**真实作者轮发现评阅材料缺口。** 新取材7348行/24结构候选/2自动合格/22排除；两目标×两模型4次生成均实际完成endpoint、无重试，费用未知。作者指出“不理解用途”，继而明确只看到单条消息、缺上下文无法评价。两候选各有6条本机context且均标CONTEXT_INCOMPLETE，旧评阅页未呈现这些材料和警告；自动配对资格不等于作者可判材料。此前收到的逐条评分已丢弃，本轮质量统一未评/上下文不足，不计算作者可用率；4次实际调用保留执行分母。另发现旧串行操作在跳过/隐藏后仍继续下一请求，后续真实轮必须遇未提交或材料不足即停。

本轮真实正文/评分均清理，source CLOSED→FINISHED/CONSUMED/exit0、双标准流0，原生正常exit0/runtime drain、端点/key与草稿均已清；证据同目录`real-author-01/`，无真实正文或逐条评分。接续修复只用合成材料：在原有反馈适配中增加本机专用context/target失效视图，页面先展示待回消息及前文/缺失提示、模型实际输入另折叠；固定`context_insufficient`只投影为no_feedback/unassessed，不改TaskRecord或模型输入。当前4次额度已用完，不新增真实读取/生成，先验证和独立评审此体验缺口，再安排后续作者轮。

**本机上下文体验修复已验证/独立评审。** 六个现有反馈文件加入localContext（前文/匿名角色/缺段/可选目标角色）的单次快照、冻结及原期限失效视图，generate参数仍只有原单条target；页面先展示目标与本机前文，实际模型材料另折叠。“材料不足，无法评价”无需填分、只记no_feedback/unassessed。合成回归59/59exit0，保留3次RED，独立只读评审无新已定位阻塞。主线程实际native假模型→新页面验证角色/缺失/缺段可见、前文未混入模型材料、邮箱继续脱敏；不足按钮返回context_insufficient、反馈分母0、双清理成功，mock请求1、正常exit0/drain且端口关闭。证据`context-fix/`，未新增真实调用。后续弃用旧无条件批循环，按单条入口逐份推进，任何未提交/材料不足即停；本轮真实4次仍全部质量未评，不能倒填为修复后的成功。

作者随后选择“先试1份修复后结果”，允许同一来源/API再用gpt-6.1-sol生成一次、无重试/自动下一份，费用未知，原20分钟本机展示前文与缺段、不保存正文或逐条评分。接续使用单条入口，证据`real-author-02/`；该新增一次额度与此前4次分别计数。

**该新增单份已尝试，未达到作者评阅。** 当前读取7366行/24结构候选/2自动合格/22排除，选前文缺文字最少的合格目标（6条前文、2缺文字，仍不完整）。同一adapter仅尝试一次，35676ms后finished/refused、approved=true、workerSettled=true，review=not_reviewable，页面未打开、无作者评分；不把它当模型已输出拒答或质量失败。driver的started与approved不是精确HTTP次数，host network_requests及费用仍未知。草稿/端点key清除、来源CLOSED→FINISHED/CONSUMED/exit0、native正常exit0/drain、CDP与端口关闭均已实测，详细回执`E:/SoulFeedback/s1-t3-author-feedback-20261025/real-author-02/run-record.md`。

只读追踪发现driver原有固定meta.code被反馈adapter的五字段投影丢弃，正常清理后无法恢复本次具体原因，记录unknown；不为补证重读正文/库或重复API请求。安全失败码保留现已最小修复：精确allowlist、可选字段单次读取、未知值/异常getter只丢诊断、不改变已确认结果。合成RED为2失败/1通过，定向GREEN7/7；主线程三套组合62/62、exit0、无skip/cancel。独立只读评审对真实执行/清理证据及诊断修复均无新已定位阻塞，详见同目录`diagnostics/`。driver已有粗粒度归并仍保留，不能把固定码解释为完整根因。本轮真实回执不倒填新字段，真实上下文体验和R4作者质量继续未评。

#### R4指定群材料续行

作者随后纠正重复询问，并再次明确允许访问此前指定QQ群，可读取数据库或查询已有动态读取办法，要求记住该许可。本机读取许可与已有来源已解决，不再重复索取；主线程按明确要求在个人记忆扩展记录该范围，具体群名/账号仍不写仓库。复用[原获取及独立库记录](2026-10-23-long-term-strategy.md#134-首份-qq-真实材料的本机获取准备2026-10-23)，先检查既有七天限定切片，不重新取钥、关闭QQ或安装工具。真实材料与合成工具记录分别保存，本次取材/公开方法核查目录为`E:/SoulFeedback/s1-replay-intake-20261024/`。

现有文件已核对存在，原读取回执为3467条文字、本人1984条/其他8人；这仍是历史读取数字，当前正文级数字核验由仅输出汇总的离线检查器执行。只读源码调查确认reader仅保留纯文字及作者/时间/消息ID，converter无引用目标字段；过滤后的相邻文字不等于原会话连续，也不能证明本人回复针对谁。工具将只报告候选数量、同秒顺序歧义和上下文人数，回复对象/源连续性标为未核实，不把群聊伪装成R2一对一来源。

通过agent-reach的GitHub只读路径查询上游，已保存当前公开源码和退出码：仓库泛搜索无结果，改从既有项目准确路径核对。QQBackup的group `40850`说明支持同会话引用序号线索、`40800`说明要求保留多段/引用结构；Tealina模型亦有quoted_seq。NapCat已有按群和起始消息读取历史的实现。这些是公开方法依据，尚未验证当前本机字段或动态兼容性，未安装或执行第三方项目。下一步根据实际候选与元数据缺口决定是否扩充限定读取工具；产品群聊语义、真实片段外发及反馈留存分别保持明确范围。

仓库外只读检查器已实现，10项合成测试exit0；主线程实际运行指定转换产物exit0，只输出数字。当前核对3467条/本人1984/其他1483、8位其他发言者、1个群会话，无重复标识/空正文/时间倒序；96条消息分布于47个同秒组。保留文字序列有541个符合10分钟及本人2–80字的相邻候选，前六条加目标窗口中单peer229、多peer258、同秒未知54；不证明回复对象或原始连续性，不将其当541对已验评测集。详细结果和命令在本机`run-record.md`与`existing-slice-summary.json`，原正文未改/未输出。独立审查无数据边界阻塞，仅将“validated”标签改为结构检查表述，10项再次exit0，不重复读取真实正文。

当前推进限定群的引用元数据补读准备：另写只输出计数的Python读取器和独立consumer，复用既有受控stdin密钥及只读加密副本，不改原七字段导出协议。只在原窗口、同群/本地会话键/sequence唯一解析引用，缺失/歧义仍未知。没有执行新动态取钥、关闭QQ或外发；候选先做合成测试与独立只读评审，随后再安排实际入口。

上述准备和首次实际入口现已完成。Python独立评审发现零作者误当第三方、复合主键误接纳，两项先复现后修复，7项测试exit0；专用consumer对17字段、null缺测、分母、错误/额外输出和子进程生命周期28项检查exit0。最初缺实现、fixture错误、null及换行反例失败均保留。主线程再用现有Python3.12/SQLCipher4.6.1经真实CLI和consumer读取纯合成加密库，2行/1个第三方引用实测成功；独立定向复审无剩余阻塞，未安装依赖。完整命令、退出码与局限见仓库外`run-record.md`及对应日志。

Windows窗口工具两次因coordinate geometry错误无法点退出，未继续重复点击；随后进程检查确认QQ已退出，沿用既有短暂调试启动/退出许可执行`run-quote-reader.ps1`，exit0。`quote-live-status-01.json`为CONSUMED/AlreadyExited，保留Win32Code121诊断，独立核对认为它不等同本次失败，具体来源未证明。原七天加密快照共6125条结构行、本人2241条，其中2220无引用值、21有引用；21中第三方≤600秒15、>600秒3、本人目标2、缺失或窗口外1，歧义/时间不早于/无效引用元数据均0。无效作者12包含于无效元数据12，不相加。结果在`quote-counts-01.json`，没有正文、ID映射或密钥。普通QQ已重新启动并观察到8个进程，登录未验证。

结构行与原3467条纯文字覆盖不同；15个唯一结构引用时间候选尚未核对双方文字、本人2–80字、敏感内容、是否第一条回复和语义，不能当作15组已验质量样本，也不能断言全群仅有15对。当前仅计数的输出不能从原541个时间候选恢复引用对象。下一完整结果是既定群范围内的本机选材预览，必要联结在下一次产物明确的限定读取中完成，不重复本次计数Live、不改R2一对一产品。真实片段外发/评分留存及R4质量仍未完成，不能据此进入R5或关闭正式验收。

#### QQ获取机制替换（2026-10-24）

作者明确要求深度调研并替换数据不全、经常干扰QQ的方法。近期结果调整为：正常运行的QQ→被动只读取钥→原授权快照认证→限定群逐行结构覆盖→本机临时预览/关闭。边界仍是已有指定群、来源与窗口，公开技术调研不恢复数据/模型研究，不授权其他会话、账号枚举、媒体下载、出网、安装或产品语义改变。旧调试取钥从默认Live退出；原失败与原工具保留，不设自动fallback。

调研比较被动扫描、QCE、NapCat/LiteLoader、Lagrange和QQ官方全群增量接口。采用被动只读原理自行实现窄入口，避免原scanner打印key、解密login.db临时落盘及未声明license问题。范围、来源与不完整性说明集中到[QQ读取操作说明](../operations/qq-local-reading.md)，不重复把本计划作为操作手册。

实现含一个绑定进程的只读扫描与固有SQLCipher HMAC、consumer输出保护、每次独立加密scratch、逐行五类状态/分母闭合和默认折叠分页预览。直接45101片段与严格资格保持独立，引用缓存/摘要不补作作者正文；历史快照不当最新消息，在线DB/WAL一致读取与云端/媒体补齐另有依赖。停止条件为本片实际入口、原失败反例及必要回归/独立只读评审回答完毕；真实QQ兼容失败时保留固定原因和解除条件，不回调试器或循环重启。

合成和原生合成接线已运行，具体候选、失败/修复、命令、退出码和未覆盖项见[本次评审](../reviews/2026-10-24-qq-readonly.md)及 `E:/SoulSyntheticLab/qq-readonly-20261024/run-record.md`。真实兼容结果随同次owner回执记录，不以READY代替最终exit，也不以此关闭R4质量、正式Goal或平台验收。

2026-10-24后续作者要求优先定位原1408正文缺失原因/可恢复来源并优化在线速度。实测原1408均为类型1/0空记录，附加正文/缓存列亦NULL；同群同原期跨ID完整身份和同seq副本均无匹配，recent最新预览外层ID亦无交集。仍不能断言为什么写成空记录或已恢复原文。FTS分区扫描瓶颈改为现有ID访问路径，保留身份/事务/分母；实测后续刷新由15.785秒到3.449–8.795秒，首次仍约34–37秒，FTS约32–75毫秒。最终113项相关测试通过，独立评审、失败与冷/热限制见[后续回执](../reviews/2026-10-24-qq-online-followup.md)及 `E:/SoulSyntheticLab/qq-online-20261024-followup/run-record.md`；不以此关闭正文恢复、媒体、长期稳定性或R4质量。

作者随后要求不要把类型归类当作原因查明，优先解决首次30多秒。下一完整结果是首次专有原群绑定/旧NULL查询的直接计时与实际执行计划、保全历史集合的优化/真实对照，以及生成事件/不同序号表示的可证原因调查；不依赖历史1408计数或当前分区猜完整性。新证据续入 `E:/SoulSyntheticLab/qq-online-20261024-cold-cause/run-record.md`，完成实际验证和独立评审前不记为首次瓶颈或生成原因已解决。

本轮追加实际结果：找到并修正引用47416与本地主键40001混用的映射，按当前目标40006、seq/time/UID与同群全时间唯一性，原1408中3份引用文字投影成功绑定（合计63字符）并独立显示，主正文仍1408 NULL、生成原因未定。去除了READY后首个HTTP请求的重复读取；完整首次仍29.7–38秒，原归档扫描22–28秒，顺序/并行试验未获稳定收益、不启用。197项Python与2项页面测试、实际HTTP清除、失败/未知及独立评审汇总到[首次与原因回执](../reviews/2026-10-24-qq-cold-cause.md)，不将此当R4质量或首次性能闭环。

后续续行优先处理完整归档扫描：先用合成证据区分逐页解密、回调与分界查询成本；当前候选改从既有、已验证的窄覆盖索引在 SQL 内求互补范围，不写源索引、不返回其它会话 ID、不裁剪类型或假定旧分区完整。真实首读与原 SQL 全身份映射对照通过后才接默认入口。来源调查扩大为同授权群内不依赖 40850 已填充的引用字段及已知 40900 缓存边，保留 3 份既有投影；生成原因仍需写入/状态变化证据。执行记录续入 `E:/SoulSyntheticLab/qq-online-20261025-v2/run-record.md`，停止条件为实际对照、已发现反例与独立评审完成，不恢复其它数据/模型研究。

该续行已完成默认接线与实际对照：两次归档15.8/17.9秒，对同次原SQL21.9/24.3秒，1408完整身份映射差异0，首次完整24.5/26.3秒。已修复schema读失败误归类为能力回退的反例，234项相关测试通过；QQ原8身份保持，独立评审无剩余定位阻塞。扩大扫描仍仅原3引用目标；另3缓存候选与其完全重合，不新增恢复，剩1405与NULL根因未闭合。完整失败、采样与并行R4负载限制见[归档提速回执](../reviews/2026-10-24-qq-archive-fast.md)。

作者随后要求“先记录目前针对QQ信息读取的调研和已有方案，然后思考如何优化”。现已在[研究与方案总览](../operations/qq-local-reading.md#研究与方案总览)集中保存读取分层、实际计时边界、已采用及未采用方案、1408/3/1405分母、开源参考与未选择的后续问题。本工作线先收口等待作者后续指示，不继续实际读取、优化实验或新增调研；已有实现与原始回执保留。本次只有文档整理和现有源码/链接核对，没有新增QQ实测，不将refresh计时误记为取钥到首屏的端到端耗时。

#### QQ在线新消息与1408条缺口（2026-10-24）

作者追加要求当前在线新消息和原1408条缺口，沿用指定群授权、不重启或干扰QQ，并在验证/独立评审后汇报。当前默认Live已直接读取原账号当前DB/已提交WAL；原快照只作稳定群身份锚点、取钥认证和历史NULL身份对照。使用现有SQLCipher扩展API的窄只读偏移VFS，保留系统锁和只读SHM；不热拷贝、不建源索引、不写源库。原群同名映射漂移先拒绝；每次请求新短事务，成功读取结束5秒后再刷新，原TTL不续期。

真实同owner在线增长已验证，末次FTS版读取2026-10-25T04:05:23Z为七天窗口6927行、4472行有直接文字、主NULL1487、真正BLOB解码失败0、原快照截止后1346；资格not_run。原1408条不是BLOB解码失败，而是SQL NULL：当前同身份1408全找到且仍NULL，主正文补入0/缓存候选0；本机普通FTS表只按原ID查询也全部未找到，同授权群16条已知正文阳性对照则全部匹配并取得投影。不能把这个负结果扩展为所有副本或云端永远没有，历史正文恢复仍未完成；在线流程继续在正常同步后识别可用补入。

首次全扫超时、统计字典被清理的失败、原生合成WAL与并发测试、92项Python/11项native/Node16及文案定向1项/PS5+27/旧Python40的命令与退出码，全部保存在[在线评审](../reviews/2026-10-24-qq-online.md)与仓库外`E:/SoulSyntheticLab/qq-online-20261024/run-record.md`。独立评审核对实际候选、失败反例、02/03真实回执、1408负结果与16阳性对照，无剩余已定位阻塞。预览关闭/自然到期均exit0并清理；最终QQ唯一顶层主进程身份保持，子进程变化不归因、不称长期稳定性。大库≥1GiB/未知新分区/云端媒体/长期崩溃率、作者效用和R4质量仍缺证，不据本片关闭正式Goal或发布。
