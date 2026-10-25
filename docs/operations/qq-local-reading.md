# QQNT 本机读取方法与格式支持

用途：记录已验证的方法、工具入口和已知失败，后续接续先复用，避免重新寻找取钥方式或重复搭建读取链。作者于2026-10-24明确要求保存方法，并参考GitHub开源项目的特殊格式经验。当前进度以[STATUS](../STATUS.md)和[S1实施回执](../plans/2026-10-24-s1-reply-development.md#r4引用包装文字缺口修复)为准；本页维护操作知识，不代替授权或当前运行记录。

## 研究与方案总览

**2026-10-24 阶段记录：作者要求先保存现状，再自行思考优化。本工作线到此交接，等待后续指示，不继续 QQ 实际读取、优化实验或新增调研。** 本节汇总已保存的证据，本次整理没有重新运行 QQ；数字不是当前在线状态的重新确认。当前进度仍以 STATUS 为准，历史失败及详细版本保留在原回执。

阅读顺序：先看下列结构、耗时和缺口，再按需要查看[替代路线比较](#调研结论与采用理由)、[最新实测与独立评审](../reviews/2026-10-24-qq-archive-fast.md)、[早期原因及引用映射调查](../reviews/2026-10-24-qq-cold-cause.md)。

### 已有读取链及各层责任

当前链路为：**正常登录的 QQ → 绑定进程被动只读取钥 → 原授权群身份确认 → 原归档缺失身份与当前已提交消息分别读取 → 身份比较、正文解析及独立投影 → 本机临时预览**。

| 层 | 已采用方案与主要文件 | 责任及保留边界 |
| --- | --- | --- |
| 准备与取钥 | `scripts/qq-readonly/QQReadOnlyPreparation.psm1`、`ReadOnlyQQKey.cs` | 绑定配置路径、唯一顶层 QQ 进程及启动时间，只读查询/读内存；不调试、注入、重启或遍历账号，key 仅内存/stdin |
| 原归档身份 | `archive_history.py` → `parallel_history.py` | 既有窄覆盖索引求中位 rowid，两路互补范围保留完整 group/time/NULL 条件；只取缺失行身份元数据，不能拿旧快照正文冒充最新消息 |
| 当前在线数据 | `online_source.py`、`native/qq_offset_vfs.c` | 主文件偏移 1024，WAL 不偏移，保留系统锁、只读 SHM及新短事务；读取当前已提交状态，不代表云端全部历史 |
| 主正文与独立来源 | `storage_diagnostics.py`、`message_coverage.py`、`quote_probe.py`、`fts_projection.py` | 主正文状态、引用投影、缓存候选与 FTS 拍平文本分开；不写回源库，不因投影成功提高严格资格 |
| 扩大来源诊断 | `expanded_sources.py` | 不依赖外层40850已填充的同群宿主扫描、已知40900边、完整身份/元数据线索及去重；默认不是每次刷新自动执行的后台任务 |
| 本机显示/选材 | 外部 `preview_controller.mjs`、`candidate_preview.py`；项目 `r4_online_source.py` | 普通 Live 首包复用已预读结果，后续刷新；显式 R4 入口固定一次选材后关闭源 reader。两者结果分母和生命周期分别记录 |

以上项目脚本在 `scripts/qq-readonly/`；外部控制器在 `E:/SoulFeedback/tools/s1-replay-intake/`。原调试启动路线已退出默认流程，仅保留历史证据。更详细的运行条件、拒绝路径和入口参数见下方操作章节。

### 已测耗时及测量口径

| 阶段 | 已保存的实际样本 | 解释 |
| --- | --- | --- |
| 旧归档完整查询 | 优化15.804/17.911秒，对应原SQL21.920/24.299秒 | 两次完整身份映射均1408条，缺失/多取/冲突0；另两次来源诊断归档18.582/18.145秒保留，但没有再做原SQL对照 |
| 当前窗口查询 | 对照运行约7.4–7.8秒 | 当前样本7235条；不能把全库、所有新分区、云端历史或媒体字节取得能力归入这个数字 |
| 新reader首次完整refresh | 24.486/26.256秒 | 从首次 `refresh()` 开始，**不含 producer 取钥、reader 构造及页面展示**，不是用户操作至首屏的端到端耗时 |
| 后续HTTP | 一次预取9.171秒，首GET75.959毫秒、重复refresh0；第二GET3.720秒、refresh1 | 首GET只复用已有结果，不可写成“首次读取76毫秒”；旧样本后续刷新3.449–8.795秒也保留 |
| 资源与清理 | 一次完整验证进程峰值52.703MiB，关闭22.598毫秒 | 峰值含对照/HTTP的整个进程；bundle清空和listener退出已验证，不是长期QQ稳定性保证 |

未清操作系统缓存，候选先于原SQL复验，整机并行负载未隔离。取钥、启动、构造与真实页面呈现未形成完整端到端分解，不能用现有阶段数据猜填。这些样本说明本机取得了收益，不能作为固定延迟承诺。

### 1408条主正文缺失与可恢复来源

| 已确认事实 | 仍不能推导的结论 |
| --- | --- |
| 原1408条主40800为SQL NULL；当前同完整身份仍全NULL | 不是1408个已有BLOB解码失败；类型1/0不证明撤回、删除或同步占位 |
| 3个目标通过实际40006/seq/time/UID、同群分区、全时间seq唯一及唯一宿主绑定引用文字，合计63字符 | 是独立引用投影，不是主正文补回、完整原文或自动资格；剩1405未找到新增匹配来源不代表永久无源 |
| 引用47416对应目标实际40006，而非本地主键40001；群引用的peer字段可能缺省 | 不套40002计算公式，不因40001不同便判另一条消息，也不只凭seq/字段名称绑定 |
| 扩大检查6082个正文宿主、530个引用结构、540块缓存、941个节点；缓存3个去重线索与已有引用目标交集3、差集0 | 不能重复计成另外3条恢复；4625次未知字段、185块未按已知模式解释的载荷不表示已完整解码缓存 |
| 已核对的开源实际更新SQL及撤回/stub条件不匹配本机目标状态 | 仍未找到创建本批 `(1,0,NULL)` 的QQ native写入路径，生成因果未确认 |

实际恢复、结构解析、资源取得和回复资格是不同层。R4“恢复本人宿主回复”的结果另归S1计划，不与这里“被引用目标的3份文字投影”相加。

### 已尝试但未采用的优化及替代路线

| 尝试 | 已有证据与当前处理 |
| --- | --- |
| 调整旧查询谓词顺序 | 同连接热测曾较快，新reader首读未稳定重现；未作为默认优化 |
| 数值rowid中点两分 | 数据分布不均，真实约26.4秒；未采用 |
| 主表rank中位两分 | 求分界额外遍历并解密主表，真实约26.8秒；保留失败，改用已验证覆盖索引求分界 |
| 加大SQLCipher页缓存 | 合成只显示同连接第二次加速，首次无收益；没有用来宣称首读改善 |
| 调整Python进度回调频率/归因GIL | 原历史串行路径没有进度回调，驱动也支持有效并行；未证明是主瓶颈 |
| 首次先完整读当前窗口、延后历史比较 | 无分区的完整当前查询实验曾失败；异步历史、取消和pending显示尚未实现，不写成已有能力 |
| QCE、NapCat/LiteLoader、Lagrange、官方QQ机器人 | 已研究格式/事件/历史能力；运行时注入、额外登录、网络历史、机器人开通等条件另有代价，目前未安装/接入，详见下方路线比较 |

当前有效优化是覆盖索引分界+两路完整归档读、FTS现有ID路径、窗口只解码一次、首包复用；没有关闭HMAC、写源索引、把活库设immutable/nolock或恢复调试器。

### 留给下一步思考的问题（尚未选择实施）

1. 优先优化的是端到端首屏、当前消息刷新、旧缺失集合复验，还是完整历史/媒体覆盖？现有阶段计时还不是端到端分解。
2. 当前首次需等待历史身份集合完成；如果改变等待关系，需要怎样表达pending/失败、维持完整比较和关闭生命周期？不能只隐藏等待或把未知填0。
3. 若继续追剩1405，下一项新证据应来自已知缓存schema、正常同身份状态变化还是新的授权数据源？未知字段和类型标签本身都不是因果。
4. 若考虑额外持久索引/缓存、云端历史或其它运行时，应先明确留存、完整性、QQ干扰与来源权限的变化；当前未选定这些方案。

### 证据导航与本次记录边界

- 当前已采用实现及最新实测：[归档提速回执](../reviews/2026-10-24-qq-archive-fast.md)；原始记录 `E:/SoulSyntheticLab/qq-online-20261025-v2/`。
- 取钥替换与最初在线事务：[只读替换回执](../reviews/2026-10-24-qq-readonly.md)、[在线回执](../reviews/2026-10-24-qq-online.md)。
- FTS访问优化、类型/跨ID/最近会话诊断：[后续回执](../reviews/2026-10-24-qq-online-followup.md)。
- 初次完整瓶颈、失败排序实验、引用ID空间更正：[原因与冷读回执](../reviews/2026-10-24-qq-cold-cause.md)。
- 固定SHA开源资料与未知字段/实际写入边界：`E:/SoulSyntheticLab/qq-online-20261025-v2/expanded-public-sources.md`、`cold-path-audit-record.md`；原公开路线及特殊格式来源见本页下方。

本次只整理项目文档、核对现有源码计时范围和链接；未运行QQ、取钥、真实数据查询、新性能实验或测试构建。未复制真实正文/密钥/ID清单，未改实现、全局记忆或配置，未提交/发布。

## 当前默认：在线已提交消息与缺失来源分层（2026-10-24）

作者进一步明确要求读取当前在线最新消息、解决原1408条缺口。仓库外 `run-candidate-preview.ps1` 的 `Live` 默认入口现为 [online_source.py](../../scripts/qq-readonly/online_source.py)：**QQ正常运行 → 绑定进程被动只读取钥 → 固定原授权群ID → 当前本机数据库/已提交WAL的只读事务 → 本机临时预览与再次刷新**。旧快照只用于授权身份锚点、取钥认证及原缺失ID对照，已不作为当前消息正文来源。没有调试器fallback、QQ重启、源库写入或热拷贝。[在线评审](../reviews/2026-10-24-qq-online.md)与[运行记录](E:/SoulSyntheticLab/qq-online-20261024/run-record.md)记录实际版本和缺口；[上一切片](../reviews/2026-10-24-qq-readonly.md)保留原快照读取证据。

操作顺序：

1. 保持原获准账号的QQ正常登录。路径不符、多个主进程或访问被拒绝时停止，核对明确来源；不自动提权、遍历其他账号或重启QQ。
2. 私有 `online-source-local.json` 只选择原账号目录、原scope配置及已编译的生产VFS。原快照先解析原群号，在线同名映射若指向另一个群，在读取消息正文前拒绝。窗口按当前时刻向前七天滚动；原1408条另按原ID与完整身份核验，不因滑动窗口丢掉分母。实际分区从原消息主键的当前行取得，并继续用群号双向核对；不把40027猜成群号。
3. 继续由既有 `preview_controller.mjs` 的 `startPreview('Live', ttl, { recoverQuotedText: true })` 持有同一owner，URL仅在本机工具内存转交页面。该兼容参数不代表当前在线获取执行R4；页面和摘要明确 `qualification_state=not_run`，未运行的资格不填零。页面每次成功请求结束5秒后再请求，每次建立新短读事务；刷新不延长最长20分钟期限，不是永久后台监控。控制器summary是READY初值，最终统计须取末次同owner `/data` 安全投影。

R4 本机选材是另一个显式入口：`startPreview('Live', 1200, { r4Candidates: true })`。它通过同一次在线读取的 `candidate_builder` 取得资格材料后关闭源 reader，只服务固定预览，避免候选编号随刷新变化。该入口的严格宿主回复恢复与本页3份“被引用目标文字投影”是不同结果，不能相加或互换；R4证据和状态见[原实施计划](../plans/2026-10-24-s1-reply-development.md)。

Node消费该固定预览时，`const base = source.url()`已经带末尾`/`；使用`fetch(base + 'data', { headers: { Origin: new URL(base).origin }, cache: 'no-store', credentials: 'omit' })`，Host由客户端自动生成，不能省略准确Origin。原材料截止按首次fetch前的`Date.now()`加返回的`remaining_ms`确定，不因再次请求或准备接线续期；capability URL、bundle正文与key只留内存。new-02曾因漏Origin返回非2xx，未读bundle且未捕获具体状态数字；补头后同source为200、没有重新读取QQ，见`E:/SoulFeedback/s1-t3-author-feedback-20261025/real-author-05/run-record.md`。后续先完成可复用native/CDP接线再启动限时取材，避免修接线占用原材料期限，不新增检查或扩大来源。
4. 逐行视图分别展示本条直接文字、同身份40900缓存候选、FTS搜索文本投影与主消息体缺失；缺失、空值、超限和真正BLOB解码失败有不同状态。缓存/搜索文本不写回40800，不视为完整格式/媒体还原，也不授予外发或自动资格。分页与展开状态在刷新后保持；到期后的慢查询结果不得重新发布到页面。
5. 核对原owner终态和退出码。密钥只在内存与子进程stdin；PowerShell及Console输出在producer/consumer边界受抑制。同步原生调用不可抢占，45秒扫描参数不是整个预览生命周期的墙钟上限；GC/immutable string清引用不承诺内存安全擦除。

扫描使用Win32查询与 `ReadProcessMemory`，进程权限固定 `0x410`，只读committed/private/readable且非guard区域；读取前重查区域资格。单块≤1MiB、总请求≤1GiB、候选≤4096、扫描≤45秒（同步调用前后检查）。候选须匹配原消息库page 1固有SQLCipher HMAC；格式/算法不匹配保留失败，不退回“打印候选/试遍全账号/强力无限扫描”。此认证是数据库已有格式，不新增项目hash、contract或gate。[Win32原文](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-readprocessmemory)。

### 在线一致性、性能与1408条缺口

`native/qq_offset_vfs.c` 通过已有SQLCipher4.6.1的扩展API注册窄只读VFS：仅主库逻辑读取跳过1024字节；WAL不偏移，沿用原文件名与系统锁。MAIN/WAL强制只读，`readonly_shm=1`及SHM_RDONLY防止改读标记；不扩展/删除SHM，拒绝写入、truncate、checkpoint等写路径，禁用mmap、immutable和nolock。生产DLL无测试writer能力。主库与FTS各自使用只读事务，不能称为跨库原子快照。[SQLite WAL](https://www.sqlite.org/wal.html)、[SQLCipher Windows只读SHM](https://github.com/sqlcipher/sqlcipher/blob/v4.6.1/src/os_win.c)。

首次真实在线读取曾超时失败。安全EXPLAIN计数证实本机4个相关索引都含40027，没有40021/40050前导索引；直接按群号全扫超出20秒。修复为同一读事务内主键点查实际会话分区、按40027索引加群号/时间约束读取，并逐行累计既有预算后才保留数据；原快照NULL锚点只取元数据，不反复读取旧正文。分区每批重新取得，不作为授权替代，也不承诺未观察的新分区或所有QQ版本。

后续性能实测定位FTS按会话分区反复扫描：当前只在可确认的现有40001唯一索引/INTEGER主键布局选择ID访问路径，保留完整WHERE和两阶段身份核对；未知结构保留原查询，强制路径执行失败仍记错误。主消息当前历史行在同一事务只点查一次用于分区和对照，窗口也只解码一次。后续刷新样本由15.785秒变为3.449–8.795秒，FTS约32–75毫秒；当时首次约34–37秒。[原冷/热样本和限制](../reviews/2026-10-24-qq-online-followup.md)。

续行已优化原归档完整查询：`archive_history.py` 默认选择已验证窄覆盖索引求互补范围、两路只读查询，原群/时间/NULL条件不裁剪；实际归档15.8–17.9秒，同次原查询21.9–24.3秒，1408完整身份映射一致，首次完整24.5–26.3秒。排序仅内存、最多200万行，只对物理稳定归档使用immutable，当前QQ仍用正常锁/WAL只读事务。能力不支持时可回完整原查询，活库别名、读取失败、身份或结果预算错误直接报错；不写源索引、不降HMAC。首次GET复用READY前已读结果，后续GET才刷新，原TTL不续期。[本次实际对照、失败及独立评审](../reviews/2026-10-24-qq-archive-fast.md)。这些是本机样本，未控制系统缓存和整机负载，不承诺固定延迟。

原窗口6125条中，4717条主40800为BLOB，**1408条为真正SQL NULL**；不是收到BLOB之后解析失败。当前按相同ID/seq/群/author/time/UID逐条核对，主正文若由QQ正常补入，下次新事务可以识别；不能给NULL猜填文字或缺失原因。

进一步元数据核对：原1408均为40011/12=1/0的空类型，四列联合1/0/0/2，散布原七天；这不证明撤回、删除或待拉取。同群同原期没有可绑定的跨localID同seq副本；最近会话预览外层ID与1408无交集，未读取预览正文。40600非空但没有已证正文指针，目标自身40801/40900/40605也均NULL。随后按实际40006/seq/time/UID及群/分区/唯一性绑定出3份其它宿主中的引用文字投影（63字符），独立显示；主正文回填仍0，确切写入原因未知。`missing_metadata.py`仅用于有界元数据诊断，遇异常存储类型/多条recent行保留未分类/歧义。

还核对两种独立本地来源：40900只接受内嵌完整身份的唯一缓存副本；`group_msg_fts.db` 只查普通 `group_msg_fts` 内容表的41701，按目标ID/群/分区/seq/UID/time绑定，不查私有分词虚表、MATCH、41702文件名或拼接token。FTS只提供可能拍平/滞后的文字投影；未找到、身份不符、来源不可用分别保留，原1408总数与本次可比对目标分开。[FTS表与来源边界](https://github.com/weq-devs/WeQ/blob/57df910da1fa8a1e2d7d2caf8551d2fb5b820468/docs/database/fts.md)。

已知格式上限：当前主库小于1GiB，生产VFS在打开/报告大小时拒绝已知不兼容的大库布局，不全局改变SQLCipher pending-byte。更大QQ库的保留页与物理锁处理仍需另行实现和验证，不能用绕锁方式继续。[布局反例](https://github.com/weq-devs/WeQ/blob/57df910da1fa8a1e2d7d2caf8551d2fb5b820468/docs/develop/db-layout-split-20261018.md)。

### 调研结论与采用理由

本次通过agent-reach的GitHub/gh后端查一手源码，并核对SQLite与QQ官方文档；未安装外部采集程序。

| 路线 | 本次核实的能力与代价 | 本次选择 |
| --- | --- | --- |
| [QQBackup/x_key_scanner v0.2.0](https://github.com/QQBackup/x_key_scanner/tree/d864bc466097666a034ee207a9808f95f7689c14) | Windows仅查询/读内存；原CLI自动遍历账号、打印成功及失败候选key，并将解密login.db写临时文件；未声明license | 借鉴被动扫描的设计事实，自行实现窄入口；不复制或运行原CLI |
| [QQChatExporter](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/docs/guide.md) | 结构与资源支持较丰富；Framework注入日常QQ，Shell另起无界面QQ并登录；普通导出限本机已同步历史 | 留作有明确兼容需求时的导出参考，不作为当前稳定性修复的默认运行时 |
| [NapCat群历史](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-onebot/action/go-cqhttp/GetGroupMsgHistory.ts) / [LiteLoader](https://github.com/LiteLoaderQQNT/LiteLoaderQQNT) | 客户端运行时/插件能力；NapCat没有完整历史保证，LiteLoader当前已archived并有账号安全警告 | 不因“有API”就替换为长期注入依赖 |
| [Lagrange V2](https://github.com/LagrangeDev/Lagrange.Core/blob/20c2ba079b5ee67156bd71419ed54ea61a24e91f/README.md) | 独立协议客户端，有服务端群历史请求；需另外登录，仍有格式和兼容缺口 | 后置，不把协议登录当作纯本地只读 |
| [QQ官方GROUP_MESSAGE_CREATE](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_message_create.html) | 2026-10-21更新文档已支持开通后接收全部群消息及富消息元素，不能沿用“只能收@”旧结论；本用户开通、入群与身份条件未验证 | 将来新增量源候选，不代替个人账号旧历史，也不自动创建/加入机器人 |

**完整性分三层**：本地库是否拥有原记录、结构元素是否解释、媒体字节是否可取得。当前在线VFS解决已提交数据的一致读取，未实现云端历史/媒体补取。正在写入的DB与WAL不能直接复制后称一致；当前不使用VSS、全库backup/export、热拷贝强制模式或自写WAL拼接。[SQLite失配风险](https://www.sqlite.org/howtocorrupt.html)。

## 旧调试路线的历史证据（退出当前默认流程）

在本机Windows QQNT环境，历史上已多次走通：**QQ正常退出 → 受控短暂调试启动取得数据库访问能力并清理该进程 → 只读加密工作副本 → 指定群及固定时间窗口查询 → 本机内存预览/安全计数**。这些记录证明旧读取链及原七天快照，不是当前默认方法。下列旧入口/步骤只保留诊断与失败证据；本次用户要求已排除再次使用此调试路线。

- 使用已保存的原加密快照；重新运行现有配置不会刷新群历史。若要更新快照，先核对既有来源和采集流程，不能把旧快照读取当最新消息。
- 复用现有`QQPreparation`及生命周期保护，不重新编写取钥、扫描其他应用凭据或安装第三方Hook。密钥只在受控进程内存和子进程stdin使用，不放命令参数、环境、文件、终端输出或回执。
- Python使用私有`runtime-paths-local.json`中的既有3.12路径及SQLCipher4.6.1。PATH中的Python3.13普通SQLite可以做合成测试，不能据此替代加密库运行环境。
- 读取器剥离工作副本的1024字节包装，保留原加密来源；按既有SQLCipher兼容参数开启read-only/query_only。WAL处理沿用现有实现，不临时手拼数据库。
- 群/窗口/本人归属来自已授权的私有配置。查询限定该群及原七天窗口，不扩大到其他会话；R2产品仍是一对一规则。
- 本机观察过QQ产品版本`9.9.31.49738-0ec32867`；启动器/实际模块路径存于私有运行配置。升级、模块绑定失败或来源变化时只定位变化，不把旧版本通过当新版本保证。

## 可复用文件

这些工具和真实来源在仓库外；仓库不保存群名、账号、凭据、真实正文或预览会话URL。

| 角色 | 本机路径 |
| --- | --- |
| 受控准备与生命周期 | `E:/SoulFeedback/tools/QQPreparation.psm1`、`QQPreparation.cs`、`QQDebuggerLifecycle.ps1` |
| 原只读加密读取器 | `E:/SoulFeedback/tools/qq_scoped_reader.py` |
| 引用元数据/候选资格/严格文字恢复 | `E:/SoulFeedback/tools/s1-replay-intake/qq-reply-metadata.py`、`qualify_candidates.py`、`quote_text_recovery.py` |
| 本机预览与控制器 | 同目录`candidate_preview.py`、`run-candidate-preview.ps1`、`preview_controller.mjs` |
| 运行路径和既有任务证据 | `E:/SoulFeedback/s1-replay-intake-20261024/runtime-paths-local.json`、`run-record.md` |
| 原文字切片 | `E:/SoulFeedback/qq-intake-20261023-225855/soul-import-v1.jsonl`；它不包含所有结构行/特殊格式，不能当完整消息历史 |

## 旧入口接续说明（仅历史，当前不执行）

1. 先读STATUS、实施回执及仓库外`run-record.md`，确认本次要增加的证据。先把诊断、资格和待核对字段在合成材料上接通，再在一次受控读取中共同产出；后续核对复用同一内存预览/句柄，不为每个小步骤重新取钥。已回答的问题、相同候选和条件不重复Live；没有新产物时保留失败，不靠反复重启凑成功。复用限于现有20分钟以内的内存生命周期，不隐式保存凭据或延长正文留存。
2. 核对QQ正常退出及目标加密工作目录尚不存在。只复用明确许可；正常退出是界面操作要求，不是重新索取指定群的读取许可。已有窗口工具两次出现`coordinate input geometry is unavailable`，不要重复同样点击或强制结束普通QQ。
3. 核对启动器当前选择的私有配置。配置文件名是每次运行的选择，不是可永久重用的入口；当前名称及已消费记录查看`run-candidate-preview.ps1`和原任务`run-record.md`。对应工作目录已存在的配置**不能原样再次执行**。后续保留旧配置/证据，用新配置和不存在的新工作目录，并将启动器选择明确指向它；不要删除旧工作目录来绕过拒绝。群、来源、窗口、账号不得顺便变更。
4. 通过既有Node控制器启动一次，保留句柄直到结束。当前Node REPL示例（只有满足前述条件才执行）：

   ```javascript
   var readerModule = await import('file:///E:/SoulFeedback/tools/s1-replay-intake/preview_controller.mjs?run=' + Date.now());
   var readerRun = await readerModule.startPreview('Live', 1200, { recoverQuotedText: true });
   nodeRepl.write(JSON.stringify(readerRun.status()));
   ```

   模块查询参数只用于新代码避免旧REPL导入缓存，不改变源码。不要自行调用底层PS而丢失NamedPipe/生命周期owner。准备阶段定时参数180秒，加载120秒，预览最多1200秒；还有初始化、TTL+10及退出/清理宽限，这些数字不是整个入口的严格墙钟上界。持续观察原句柄终态，不因刚超过某个数字自行重启。
5. READY表示加载完成，尚不是整个运行exit0。既有producer在调用consumer前已经确认其调试QQ清理；**不要在每轮READY后自动恢复普通QQ**，也不要因此反复要求作者退出。此前恢复动作是主线程另行执行的Start-Process，不是配置文件或读取器自动恢复能力。作者需要使用QQ时可以自行启动，已加载的预览不再依赖QQ进程；若明确要求主线程恢复，则按私有运行配置启动一次并记录，不把进程数当登录或会话可用证明。
6. 会话URL只在本机控制器内存转交`open_in_codex`。不要打印/保存URL，不读真实预览DOM、截图或把body拿到模型上下文。预览只在loopback，内容在进程/浏览器内存；不承诺操作系统内存安全擦除。
7. 如需诊断，在本机Node内存读取自己的`/data`，用`safeRecoverySummary(bundle.recovery)`及`safeRecoveryDiagnostics(bundle.recovery_diagnostics, bundle.recovery)`投影后才输出/保存；直接字段预览数量另经`safeDirectTextPreviewSummary(bundle.direct_text_preview_summary, bundle.recovery)`验证。清除响应和正文对象绑定。恢复、诊断和待核对预览分别计数；无值、长度、字节、消息ID或每候选正文进入回执。旧运行没有的新字段不能追溯补认。
8. 成功路径核对原句柄的CLOSED→FINISHED→真实进程exit0。失败可能只有FAILED，或FINISHED exit1且从未READY/CLOSED；仍需确认原owner和子进程退出/cleanup，不能等待不可能出现的CLOSED或另起Live。分别记录`exitCode`、`preview_cleanup_confirmed`、控制错误和标准流字节数。仅READY、页面可见或固定计数正确，都不代替终态。结束后更新原运行记录，阶段结论仍回STATUS。

所有PowerShell脚本首行设置`$ErrorActionPreference = 'Stop'`，文本读写显式UTF-8，原生命令后立即核对退出码。配置和脚本变更先做相应合成检查及独立核验，不把每次接续变成全仓重构建。

## 结果和失败怎么解释

| 观察 | 可得结论与下一步 |
| --- | --- |
| `CONSUMED` + 已确认清理 + consumer最终exit0 | 该次受控读取/预览生命周期完成。既有回执中的Win32Code121单独保留；不能只据121判失败，也不能猜其具体来源 |
| `QQ_STILL_RUNNING` | 正常退出条件未满足；不杀用户QQ、不重复取钥 |
| 工作目录已存在 | 上次已消费该配置；保留证据，准备新工作副本，不清目录重试 |
| 模块/source/key/schema绑定失败 | 保留固定错误；检查版本/路径/来源变化。不要泛扫其他进程、换用无关凭据或放宽来源限制 |
| `MISSING_TEXT` | 目标或reference文字缺失；优先级在后序资格检查之前，后序排除0不等于通过。null槽还可能包含身份/时间联结失败，不能直接解释为没有原消息 |
| `quote_text + unknown`且绑定未失败 | 已进入引用＋文字形态，查看同次字段拒绝诊断。已保存实测定位到未知扩展及部分重复字段，含义仍未完整确认；不能猜测移除未知字段、媒体或缓存保护 |
| recovered增加但qualified不增加 | 恢复仅解决文字可读性，仍有时间/首条回复/字数/敏感提示/预算等资格条件；两种分母分别记录 |
| qualified为0或有候选未评 | 材料/评分缺口，不是模型可用率0，也不代表“像本人”验证完成 |

### 未知扩展与本人核对

后续定向公开核对未找到47411/47416/47418的明确定义；47423仅有未命名“多态扩展”说明，没有可靠repeated声明。已定义字段可作精确兼容参考，但不能据字段编号、出现频率或wire2就把未知引用扩展当已完整解析。资料及有限搜索的无命中记录见`public-quote-fields-20261024.md`。

因此，工具另提供**本机直接文本字段、待人工核对**的独立折叠区：只从同次已绑定行中读取满足类型/seq/time/唯一直接45101/UTF-8/媒体guard/尺寸约束的字段，未知扩展不递归、不作为文字。新预览不替换strict reference、不进入target/context、不增加strict recovered或automatic qualified，也不代表已还原完整可见消息或证明语义回复对象。未知47423可能影响引用关系，未知text属性可能影响展示；作者需核对选中的目标、直接文字和上下文是否确实配对且可评。

此分层仅帮助本机选材。若后续采用人工确认但strict尚未支持的材料，必须保留该来源状态及原失败，不能改记为自动合格；具体外发、正文及评分留存仍按选定内容另行明确。本机展示不新增这些授权。

## 当前格式边界及开源参考

2026-10-25 补充核对：WeQ 固定版本提供了 `47416`、`47423` 等引用元数据/轻量元素定义，部分命名与 QQBackup 不一致。它们只用于提出严格身份与结构诊断，不把旧“未知”状态直接改为已恢复；宿主消息的直接回复也不是被引用目标的原正文。当前首次扫描与原 1408 条的追加调查、失败试验和独立评审见[最新回执](../reviews/2026-10-24-qq-cold-cause.md)。

现有原读取器只保留纯文字。严格引用恢复仅接受已绑定的一段前导type7及随后type1文字，取直接`45101`，不从`47413`摘要、`47710`引用缓存或`40900`补作本人正文。非文字、未知字段或不满足严格检查的内容仍保留缺口。

2026-10-24已核对三个项目的公开README、指南和执行源码。特殊格式并非全都没有解决办法，但要分别核对“结构解析 → 资源定位 → 取得实际文件 → 展示/导出”。路径、URL、MD5、fileUuid或下载接口存在，不证明历史资源仍可取得。本轮没有安装或运行这些项目，没有请求真实媒体。

| 格式 | 开源实现中已确认的能力 | 仍需区分的限制 |
| --- | --- | --- |
| 图片、文件 | QQChatExporter资源层检查本机缓存、委托下载，并核对文件存在/非空；NapCat可调用QQ的downloadRichMedia并等待完成事件。[资源处理源码](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/qq-chat-export-server/src/resource/handler.rs)、[客户端文件API](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-core/apis/file.ts) | 数据库元数据不是原文件；缓存丢失、鉴权/链接过期或服务端资源不可用仍可能失败 |
| 收藏/自定义图片表情、商城表情 | QQChatExporter可读取收藏列表的path/emoPath；保存时对本机路径复制、对HTTP源下载，检查实际字节并按magic bytes调整扩展名；商城表情有CDN候选URL。[表情资源路由](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/qq-chat-export-server/src/api/routes/stickers.rs) | 列表里有表情或URL不等于下载成功；不能假定所有自定义表情使用同一种编码 |
| 普通QQ表情 | NapCat可转换face id/raw等语义；QQChatExporter能读取内嵌face_config列出系统包。[消息转换](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-onebot/api/msg.ts)、[系统表情处理](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/qq-chat-export-server/src/api/routes/stickers.rs) | 系统包条目可出现空path/downloaded=false；本轮没有确认普通表情全部原始动图可导出。Unicode字符本身另属文字 |
| 语音 | QQChatExporter有SILK→WAV本地转码，失败保留原SILK；NapCat在取到文件后可调用FFmpeg转换。[SILK转码器](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/qq-chat-export-server/src/resource/transcoder.rs)、[GetRecord](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-onebot/action/file/GetRecord.ts) | 取得文件、成功解码、语音转文字是三种能力；此处不宣称已有转写或本机音频验收 |
| 视频 | QCE资源层处理video；NapCat有视频URL/filePath转换及资源下载路径。[资源处理](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/qq-chat-export-server/src/resource/handler.rs)、[元素转换](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-onebot/api/msg.ts) | 时长/尺寸/URL解析不等于视频内容已恢复，已过期历史资源不保证可补齐 |
| 引用、合并转发、Ark/JSON卡片 | nt_msg_db_util记录40800结构与40900部分快照；NapCat有目标消息查询、getMultiMessages/FetchForwardMsg和Ark bytesData转换。[40800说明](https://github.com/QQBackup/nt_msg_db_util/blob/317024ce2c5e3482fdf9f310a5a7159ab4927e34/db_docs/c2c_msg_table/40800.md)、[40900说明](https://github.com/QQBackup/nt_msg_db_util/blob/317024ce2c5e3482fdf9f310a5a7159ab4927e34/db_docs/group_msg_table/40900.md)、[消息转换](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-onebot/api/msg.ts) | 快照可能不完整；有resid/卡片内容不等于嵌套消息/媒体全已取得。引用缓存仍不能作当前本人正文 |

### 后续采用顺序

1. **离线结构参考优先nt_msg_db_util。**借鉴40800/40900字段、会话类型差异、UTF-8和未知wire处理，将文字/媒体/引用区分。其全库明文导出和精简库脚本不是当前限定读取的替代；README的Python>=3.14等依赖也未安装。[README](https://github.com/QQBackup/nt_msg_db_util/blob/317024ce2c5e3482fdf9f310a5a7159ab4927e34/README.md)、[C2C parser](https://github.com/QQBackup/nt_msg_db_util/blob/317024ce2c5e3482fdf9f310a5a7159ab4927e34/msgdb/c2c/parser.py)。当前先用已验无正文诊断定位引用字段差异，不猜测放宽接受规则。
2. **资源管理借鉴QQChatExporter。**分别保留元数据可解析、缓存命中、下载尝试、文件验证成功、转码成功、失败和跳过；不把缺媒体改成空文本或成功。其完整采集/导出模式依赖QQ运行时，standalone只是读取已有导出；Framework/Shell模式有不同启动/加载要求。[运行指南](https://github.com/shuakami/qq-chat-exporter/blob/4ae4b700939346b46b05b46346fb5c5c5f08b081/docs/guide.md)。这是设计经验，未接入Soul媒体导出。
3. **客户端API作为需要实际资源时的独立路线。**NapCat公开[napi映射](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-core/external/napi2native.json)与[appid映射](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-core/external/appid.json)包含`9.9.31-49738`对应条目，仅作为版本线索，不冒称本机格式回归通过。实际采用涉及登录QQ、Hook/注入、缓存和鉴权有效性、网络及文件留存，按具体用途另行安排；不把一个launcher的管理员要求泛化为所有模式。

特别记录：[NapCat file.ts](https://github.com/NapNeko/NapCatQQ/blob/3420f0b76d7dc0ac92cde1663f21ea27f61e13bb/packages/napcat-core/apis/file.ts)的图片rkey获取在客户端packet失败后可能回退第三方服务；商城表情也可请求腾讯CDN。因此“本地处理/本地导出”的项目介绍不能替代逐条网络路径检查。当前只借鉴公开实现，不安装Hook、下载私有资源、扩读其他会话或恢复已暂停的模型/行为研究。

完整项目/格式矩阵、精确源码定位、维护信息、失败查询和本机未测项保存在`E:/SoulFeedback/s1-replay-intake-20261024/public-special-formats-20261024.md`；对应`public-meta-*`、`public-tree-*`、`public-source-*`日志均为公开资料。此次三个项目足够回答结构/资源层差异，停止泛搜，不重复探索已验证的本机取钥与只读链。
