# QQ 空记录成因核验与在线读取性能优化

日期：2026-10-24，America/Los_Angeles；最终实测 UTC2026-10-25。执行/集成：主线程；独立只读评审：`/root/review_qq_replacement`，gpt-6.1-sol/high。起点 `codex/soul-review-20261024` / `300ad958aa5b512fe70cb897b4db49310e15cb8d`，沿用未提交工作树，未更改原 S1 无关 dirty。前序事实见[上一回执](2026-10-24-qq-online.md)。

**FTS 查询瓶颈已定位并优化；1408 条的写入/缺失原因尚未确定，正文仍未恢复。** 新增证据将它们收窄到同一种空消息类型记录，排除了本次检查范围内的跨 ID 同序号正文副本及最近会话预览来源，不能据此把未知原因写成撤回、删除、未同步或永久丢失。

## 实证结论与实现路径

原始安全数据与失败记录在 `E:/SoulSyntheticLab/qq-online-20261024-followup/`；完整命令/环境/执行者见其中 `run-record.md`。只保留固定状态、聚合计数、计时和进程元数据，无真实正文、密钥、消息 ID 清单或预览 URL。

| 证据 | 可支持的发现 | 实现或后续路径 |
| --- | --- | --- |
| `metadata-01.json` | 原1408全同身份仍NULL；全部40011/12/13/41为1/0/0/2；均非本人，seq均非0；40800/40801/40900/40605均NULL，40600均非空BLOB | `missing_metadata.py`只读取有界标量及typeof/length，不推定生命周期原因 |
| `metadatalinkage-01.json` | 与同群同原七天4717条主BLOB对照，忽略localID后的完整身份匹配0，连相同seq/peer/分区候选也0 | 不把数量巧合或模糊相似文字拼成恢复，不扩展读取其他群 |
| `profilebefore-01.json` | 后续刷新15.785秒中FTS11.430秒；FTS执行计划用分区索引与临时分组，没有ID查找 | `fts_projection._id_hint`选择现有可证ID访问路径，保留所有WHERE与两阶段身份校验 |
| `profileafter-01.json`、`profiledetail-01.json` | FTS变为ID查找，32–75毫秒；后续刷新分别8.795和3.449秒；所有原1408比较结果保持 | 同一主事务历史行只读一次、窗口只解码一次；没有跨刷新缓存旧结果 |
| detail 的 `sources` | group_msg前缀表2个，仅现有主表1个具备40001/40021/40800；原群最近会话唯一1行，外层ID与1408无交集 | schema-only与精确群元数据检查后结束这条来源；没有读40051正文 |
| `python-final.log`、`qq-after-validation.json` | 113项相关测试OK/exit0；QQ8→8且8个原身份保持，唯一顶层主进程保持，采集进程0残留 | 仅本轮行为与进程观察，非长期崩溃率或作者界面验收 |

## 1408 条：查明了什么，仍不知道什么

四个列的绑定来自固定版本的一手代码：[WeQ row_to_message](https://github.com/weq-devs/WeQ/blob/57df910da1fa8a1e2d7d2caf8551d2fb5b820468/packages/codec/src/domain/msg/row_to_message.ts#L90)。它们分别是消息类型、子类型、发送来源/方向与发送状态。该项目把类型1命名为NULL；名称与分布是证据，不是腾讯全部版本的生命周期规范。

原1408在当前主库中仍是同身份的1/0/0/2空记录，散布整个原七天窗口，不只集中于一个日期。其40800正文、40801装扮信息、40900缓存、40605均为空，40600只有非空状态类BLOB。公开QQBackup40600定义仅有status_timestamp/marker，没有已证实的正文或副本指针；未把未知二进制强行解成文本。

同群同期4717条主BLOB记录中恰有1408条2/1/1/2，但实际跨ID配对为0/1408：比较了seq、UID、peer、group、author、time、分区值及分区类型，较宽的同seq/peer/分区也无匹配。因此不能据计数相等把这些正文转给空行。对照仅涵盖同群、已绑定分区及原七天，不能扩大成所有历史副本不存在。

公开源码还给出了不能轻率归因的反例：删除路径可用1/1且保留40800，撤回也可能多次改写灰条后停在2/1；有灰条正文的历史stub不等于SQL NULL。没有观察到这些原ID由非空转空或由空补入，不能声称已证实删除、撤回、未拉取或后台清理。[删除实现](https://github.com/weq-devs/WeQ/blob/57df910da1fa8a1e2d7d2caf8551d2fb5b820468/packages/service/src/account/msg.ts#L536)、[撤回反例](https://github.com/weq-devs/WeQ/blob/57df910da1fa8a1e2d7d2caf8551d2fb5b820468/packages/db/src/msg/anti_recall.ts#L314)。

本次新增恢复来源核验只使用同一个nt_msg.db：先检查schema，再以40010=2、40021=原群筛选recent_contact_v3_table，未把其40027排序号当主消息分区，也未强制40030私聊对端等于群号。实际只有1行、预览非空，但外层msgId不属于原1408，因此没有读取40051预览字节。这只否定当前精确ID关联，不证明预览内部没有任何其他片段。[实际会话查询](https://github.com/weq-devs/WeQ/blob/57df910da1fa8a1e2d7d2caf8551d2fb5b820468/packages/db/src/contact/recent_contact.ts#L224)。

本轮未发现额外普通群正文表或公开群冷库路由；没有解密其他账户、私聊/频道库、原始WAL雕刻、扫描QQ日志全文或通过QQ界面/协议强制拉取。原1408的恢复数仍是0。下一次正常同步若提供可核验正文，现有在线事务会重新识别；关闭后不会自动后台执行。

优化后再以新生产查询路径做一次真实阳性核验，`ftsvalidation-01.json` 为status OK/CONSUMED/exit0：原1408精确ID仍无FTS记录，另16条同群已知正文的元数据与FTS投影16/16成功，未出现身份/查询错误。没有凭全是missing的样本就宣称新索引路径正确，也未把这16条当原1408恢复。

## 性能结果及可比性

使用相同本机运行时、同一授权群、当前生产VFS；每次独立启动一个受控reader，在同一reader内连续两次刷新。计时含Python测量与EXPLAIN开销，不含前置被动取钥与reader构造。第二次是相对热样本；源窗口、后台负载和缓存不冻结，不是统计基准。

| 样本 | 首次刷新 | 后续刷新 | 后续FTS | 后续窗口/历史点查 |
| --- | ---: | ---: | ---: | --- |
| 改动前 | 48.437秒，FTS分支失败 | 15.785秒 | 11.430秒 | 主查询9次共3.523秒，未细分 |
| 改动后第一次 | 37.297秒 | 8.795秒 | 61.364毫秒 | 主查询5次共8.208秒，未细分 |
| 改动后细分观察，生产代码未再变 | 33.570秒 | 3.449秒 | 31.934毫秒 | 窗口1次2.879秒；历史ID4批82.815毫秒 |

改动后首次FTS为75.516/53.279毫秒，均成功。改动前首次1655个FTS目标是query_failed，不能记为missing或整次全成功。改动后两轮均为ID查找、无FTS临时排序；text查询没有命中可展示目标，`samples=0`表示未到达，不是证明正文查询零成本。

两次改动后后续刷新8.795与3.449之间没有新的生产代码变动，差异不能继续归功于代码。首次刷新仍有约34–37秒开销；细分显示主窗口首次约8.2秒、后续约2.9秒，其他首次开销没有全部单独归因。不能把总时间减法当独立测量，也不能承诺固定3.45秒。

FTS改动保留原查询语义：只选已存在、唯一、非partial、仅40001的索引；或在确认单列INTEGER主键确为rowid别名的布局使用NOT INDEXED；其他布局使用原查询。SQLite说明NOT INDEXED仍可利用rowid，但INDEXED BY是强制约束，不存在或不可用会prepare失败，不能称自动fallback。这里只在无法确认适用结构时回到原策略，实际强制查询失败仍保留错误。[SQLite官方语义](https://www.sqlite.org/lang_indexedby.html)。没有源库建索引、ANALYZE、checkpoint或删除安全检查。

主流程改动是将当前历史ID点查集中到read_window，并在同一主事务用这批行推得分区、比较1408与读取窗口；不再重复4次点查。窗口StorageDiagnostic只构造一次，摘要与逐行展示复用。正常新的刷新仍开启新事务，没有因提速使用旧快照或旧正文。

## 运行验证与独立评审

主要命令及环境在仓库外run-record.md，所有命令由pwsh执行并立即检查原生退出码，日志UTF8。实际最终命令：现有Python3.12/SQLCipher运行时、生产/合成writer DLL变量下，`-B -m unittest discover -s scripts/qq-readonly -p test_*.py -v`，**113 tests OK/exit0**，`python-final.log`。生产VFS及既有JS/PS预览控制链未改，复用前序对应证据，不重复声称本轮重跑；新增仓库外PS诊断入口及校验分支的实际运行见各Metadata、Profile、FtsValidation回执，不能称全部PS未改。未运行与本片无关的Rust/desktop构建。

新增红绿覆盖ID访问计划、唯一索引引用、单次窗口解码、类型异常投影、跨ID反例、最近来源群/私聊隔离与歧义、计时器补丁恢复及敏感输出抑制。首次元数据实现、linkage缺失、错误enum投影、最近行截断假阴性、profile细分测试适配失败和patch上下文未匹配均保留，未用最终绿灯覆盖失败。

独立评审先看实际候选和反例，再核对before/after/detail安全JSON与原始日志。发现并修复：异常TEXT/BLOB枚举可无界进入Python、sequence_only计数命名误导、recent LIMIT3可能造成假无交集；定向复审后无已定位实现/证据阻塞。索引、事务、分母、查询失败、冷/热差异及未到达text查询均经核对。评审者未运行真实源、构建或本轮测试；退出码来自主线程执行回执。[独立评审记录](E:/SoulSyntheticLab/qq-online-20261024-followup/independent-review-final.md)。

阳性验证后的最终进程检查见`qq-after-validation.json`：QQ8→8，8个原PID/创建时间身份保持，配置路径唯一顶层主进程保持，owned采集进程0。所有本轮真实诊断为CONSUMED/ReadOnlyScan、child exit0、stderr0；stdout是经过固定schema验证的聚合JSON，不含正文/密钥。没有重启或控制QQ。这些证据不证明长期无闪退、登录状态或作者完整使用体验。

## 剩余边界

优化及本轮原因/恢复源调查可在当前范围收口，**1408条具体写入空记录的原因和原文恢复仍未完成**。目前已检查来源不能提供可绑定正文，不以“NULL类型”命名掩盖未知机制。原库首次扫描、未知新分区、≥1GiB布局、云端与媒体、长期稳定性、R4质量和正式Goal仍按前序边界处理。本轮未提交、推送、安装或发布，也未扩大真实数据权限。
