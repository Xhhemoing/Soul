# DATA-01：迁移、恢复与遗忘边界设计草案

日期：2026-10-19；2026-10-20 续写。状态：**L1 的 N1 测试专用存储验证已完成本片范围，实际结果与独立评审见第 10 节。生产恢复与 N2/N3 未启动**。此前设计评审及有限实验仅按各自原版本解释。

本草案最重要的限制是：遗忘当前库中的 CK，不能追溯销毁已经复制到离线旧备份中的 CK。若数据库、根密钥和同库遗忘记录一起回滚，仅凭旧包内部信息无法判断备份后发生过哪些遗忘。不得把“增加墓碑”写成绝对保证，也不得为解决此问题自动增加出网或跨设备协调。

## 1. 范围与依据

源码可行性核于 `2e37a6e`。本轮密钥并发锁修复不构成备份、迁移或跨机恢复实现。

目标是形成可以评审的现状/差集、反例、选择及未来验收。非目标包括：新增生产 API、schema、锁文件、哈希、baseline、gate 或冻结 contract；批准任何密钥方案；实现备份；读取真实库/密钥/导出；开启研究输出或网络；新增 Goal 1 关闭条件。

权威关系：[ROADMAP](../ROADMAP.md) 第 5、8 节安排 DATA-01/02，DATA-01 依赖 M1、RES-01；[PRODUCT_LOCK](../../../PRODUCT_LOCK.md) 的 v0.1 砍/留表将本人全量导出与研究落盘列为 v0.2；[SECURITY](../../../SECURITY.md) 保留 CK 遗忘、无正文审计和既有威胁模型。作者已授权提前设计，未豁免 Goal 1/Q2/M1 实施前置。正式 G-L 暂缓、系统 G-M 后置，均不改写为通过。

证据等级：`[V-source]` 为直接阅读到的源码/规范，非运行验证；`[V-experiment]` 为第 6.6 节实际运行的有限合成对照；`[H]` 为推导；`[T]` 为候选设计或尚待决定/验证项。完整未来验收矩阵仍未运行，不以部分实验代替。

## 2. 现有能力与 DATA-01 的差集

| 证据 | 当前可以确定的事实 | 尚不能据此声称的能力 | 对后续路径的影响 |
|---|---|---|---|
| E1 `[V-source]` `docs/ROADMAP.md` 第 8 节、`docs/PRODUCT_LOCK.md` 砍/留表 | DATA-01 需分别定义版本迁移、本人导出/恢复、研究聚合导出；DATA-02 要求不重生已遗忘内容 | v0.1 已有完整备份/恢复产品入口 | 三类用途必须分开定义，不借现有研究预览充当个人备份 |
| E2 `[V-source]` `crates/soul-store/src/store.rs::SqlCipherStore::open`、`sql.rs` | SQLCipher 后端与首读密钥校验；当前存储 schema 为 7；较新/非法 stamp 在写 pragma/DDL 前拒绝；加法 DDL 与 stamp 同事务 | 任意历史版本均完整迁移，或有任意版本降级转换 | 版本支持清单按实际旧格式编制；现有打开会升级，不能拿唯一源包直接试开 |
| E3 `[V-source]` `crates/soul-schema/src/common.rs::SCHEMA_VERSION` | 领域 JSON 契约版本为 `1.0.0`，不同于存储 schema 7 | 一个位于包中的版本号能覆盖数据库、JSON、密钥封装和产品兼容性 | 各版本语义必须显式区分，暂不规定新包字段或版本号 |
| E4 `[V-source]` `keys.rs::KeyProvider/DpapiKeyProvider/TestKeyProvider`、`docs/SECURITY.md` | Windows 通过 DPAPI 保护 KEK，KEK 分别包装 DEK 和 CK；现有 provider 按本机登录账户保护；TestKeyProvider 是测试替身 | 把 `keys.dpapi` 与库复制到另一账号/机器就能迁移；测试种子可以用于真实产品恢复 | 跨机需单独密钥策略；不可用测试 provider 掩盖平台差异 |
| E5 `[V-source]` `store.rs::content_key_destroyed/ensure_content_key`、`forget.rs::execute_forget_outcome` | 当前库删除 CK、写 `destroyed_content_keys`、正文清理及领域失效在同事务；已提交销毁与 WAL 清理状态分开 | 当前库墓碑能撤销外部旧副本，或能由旧包推导后来遗忘 | 恢复前必须明确删除状态从何而来、是否会与备份一起回滚 |
| E6 `[V-source]` `import_ops.rs::ImportRuntimeLease/recover_import_operations`、`session.rs::Session::open` | 规范路径 OS lease，取得新持有期后协调导入 interrupted、assistance 和提醒恢复 | 备份快照一致性、跨目录替换原子性、多库合并和多端同步 | 新恢复操作可复用物理所有权原则，不能把旧操作日志当恢复协议 |
| E7 `[V-source]` `session.rs::OWNER_PROFILE_ID`、`store.rs::content_key_aad`、`import_ops.rs` | owner profile 用固定 UUID；CK 包装 AAD 绑定 CK UUID；导入有 namespace 与密封自然身份 | UUID 相同即同一现实人/库；DPAPI 同账户即同一个人；把密文换 ID 后仍可解密 | 跨库来源、身份映射与 AAD/重封装须另审，不能直接按主键 upsert |
| E8 `[V-source]` `research_preview.rs`、`session.rs::research`、RES-01 矩阵 | 当前研究只预览不落盘；事件按主体和 bucket 过滤；档案轴由当前实现标为 Owner/Bucket | 本人备份许可包含研究许可，或当前所有研究派生路径都已有完整许可链 | 沿用 RES-01 的许可张力作为后续设计输入，不因可恢复而可研究 |

E2 的“较旧 stamp 可打开”不等于所有旧数据完整可迁移。`sql.rs` 已明确：旧版未记录的历史遗忘，升级加表无法补造；D74 也不允许给无 external ID 的历史伪造索引。数据包的接受条件必须核对真实覆盖，不用 stamp 代替证据。

## 3. 必须正面回答的反例

### 3.1 旧 CK 随旧库回滚

`[H]` 在合成时刻 t0，库中有 Memory M、CK K、包装 K 的 KEK 和可打开库的 DEK，制成完整备份 B0。t1 在当前库明确遗忘 M：删除 K、写墓碑、使引用失效，并完成 WAL 清理。t2 若恢复逻辑直接用 B0 替换当前库及密钥材料，B0 仍有旧 K，且没有 t1 的墓碑；在原 DPAPI 上下文或未来可解包的迁移密钥下，M 可重新读取。

这不是现有公开恢复功能的已复现 bug：本轮没有执行备份/恢复，现有 v0.1 也未提供 DATA-02 入口。它是新增恢复能力必须处理的具体设计失败路径。当前库完成 CK 销毁的承诺继续成立；对外部旧副本的追溯销毁不能伪称已实现。

两段历史可向恢复程序呈现完全相同的 B0：历史 A 在 t0 后没有遗忘；历史 B 在 t1 遗忘后丢失全部最新状态。若恢复程序只得到 B0 和同样的解密材料，两者输入相同，不可能据此区分。即使 B0 的内部审计链完整，也只说明备份时的链，不能证明没有后来操作。

| 现有手段 | 能解决什么 | 为什么单独不能解决该反例 |
|---|---|---|
| Git/源码 SHA | 标识读取逻辑版本 | 不记录个人库在备份后发生的遗忘 |
| schema/包版本 | 决定能否解释结构 | 相同版本可以对应两段不同删除历史 |
| UUID/主键/唯一约束 | 限制库内身份与冲突 | 旧行与旧 CK 本来就是合法且唯一的 |
| 事务 | 避免一次写入半提交 | 可以原子地恢复一整份已经过时的状态 |
| 类型 | 禁止结构或状态误用 | 无法制造已经丢失的删除事实 |
| 普通回归测试 | 显示并约束已定义恢复行为 | 不能让只持旧包的程序获得缺失历史；应验证它拒绝超出可知范围的恢复 |
| 同包墓碑/校验摘要/链 | 发现部分缺失或篡改，保留包内已知删除 | 包和删除状态一起回滚时仍一致；新增 hash 不解决新鲜度 |

因此本文不提出新增 hash、baseline 或 gate。即使将来采用独立删除状态，也只能约束受管理恢复入口；已离线持有可解密旧副本的人不在可追溯销毁能力内。

### 3.2 换机器与错误的“修复”

`[H]` 将合成库与 `keys.dpapi` 从账户/机器 A 复制到 B：现有 provider 没有跨机恢复协议，DPAPI 解封可能失败。换成 TestKeyProvider 或生成全新 KEK 不会让原 CK 解开；换新 DEK也不会让旧页正确解密。当前密钥并发锁修复仅解决完整读写竞争，不产生可携带恢复密钥。具体 DPAPI 凭据迁移/域环境行为需 Windows 实机验证，不能推广为所有环境都一样。

### 3.3 合并、重新编号与用途洗白

`[H]` 两个独立库都使用固定 owner UUID，直接合并可能误认同一人；UUID 冲突按覆盖处理可能丢失纠正、证据或审计。给旧内容换 CK/行 UUID 还会使原墓碑匹配失效，且 AAD 绑定要求真实重新密封，不能只改 JSON 指针。个人备份中的 third/mixed 或研究 deny 行若被恢复为 self/bucket，则是用途升级，不能由“本人点了恢复”自动授权。

## 4. 恢复承诺的三种候选

以下均是 `[T]` 选项，尚无产品决定。作者已选择优先细化 A 类局部恢复范围，具体损坏模型与信任条件尚待决定（见第 6 节）；若主要用例是原设备全损，必须先回答 C 的信任前提，不能悄悄把 B 包装成完整恢复。

| 候选 | 接受/拒绝边界 | 收益 | 代价与未解决项 |
|---|---|---|---|
| A：保留当前删除权威的受限恢复 | 只在仍有可信、未随源包回滚的删除状态，且能核对原库范围和全部删除依赖时，恢复未撤销部分；无法核对则不解封/交付正文 | 可先限定同一受管理数据来源的局部损坏恢复；不默认 merge | 当前没有跨库来源/删除状态完整性契约；仅有一份旧包或本机全损时不能承诺内容恢复；需要决定如何确认“可信且完整” |
| B：拒绝内容恢复或仅恢复可证明安全的部分 | 没有可信删除状态时拒绝正文恢复；若以后允许恢复有限元数据，必须证明它不包含已遗忘内容或敏感引用，否则也拒绝 | 行为诚实，避免错误承诺 | 不满足全量灾难恢复需求；元数据也不天然安全，不能默认释放人物、来源或明文摘要 |
| C：依赖独立、可存续的删除状态 | 在数据库/包之外选择受信删除权威或密钥撤销机制，并定义其断连、回滚、丢失和恢复规则 | 可能覆盖更广的受管理恢复情形 | 多一次不可失的信任依赖；若该状态也一起回滚，问题重现；硬件、用户离线记录或设备协作各有恢复/撤销代价，必须单独决定与评审；本文不选供应商、不启网络 |

“用户确认恢复到旧时间点，并承认遗忘内容会回来”改变 DATA-02 现有“不重生”要求，不能作为默认绕过。若作者希望这种能力，需显式重审产品/安全决定；本草案不授权该改变。

受限恢复仍需注意：只并入 `destroyed_content_keys` 表不足以处理重编号或历史无墓碑。未来必须先在原来源身份下核对删除范围，再做任何重包装/重密封；不能以先解密展示、后筛除来达到“不交付已忘内容”。如何在损坏/缺失元数据时核对必须有明确拒绝路径。

## 5. 数据、密钥与身份的候选边界

### 5.1 replace 与 merge

建议首个设计增量只讨论 replace 到**隔离候选目录**，最终替换仍需用户看到明确影响并确认；不是立即覆盖活动库。merge 应为独立后续能力，依赖来源身份、冲突及遗忘传播决定。两者均不能越过第 4 节的删除可知范围。

| 方面 | replace 需要决定/验证 | merge 额外需要决定/验证 |
|---|---|---|
| 活动数据 | 停止新慢任务、等待物理 owner 结束，取得正确规范路径所有权；保留目标当前删除状态 | 同时保护来源和目标，明确固定锁顺序与事务范围，禁止两个存储互等 |
| 一致快照 | 使用可验证的一致备份路径，评估实际 SQLCipher/驱动支持；不能在活动 WAL 下只复制主库 | 跨库读取快照与目标提交边界，避免读取期间来源变化 |
| 失败与切换 | 在隔离副本做兼容/解密/证据检查；DB、平台密钥和必要配置不得新旧错配 | 冲突整次拒绝或明确部分规则，禁止静默最后写覆盖；需可判定提交回执 |
| 原子性 | Windows 多文件切换不是一个 SQLite 事务；需将安装态和崩溃恢复设计清楚，未证明前不声称原子替换 | 目标事务不能证明源授权/删除状态始终有效；提交前须重新核对 |
| 回滚 | 失败保留当前可用库与删除事实；切换后发生新遗忘不能用旧副本回退而重生 | 已提交合并与后续遗忘必须分开；撤销合并不恢复已销毁密钥 |
| 审计 | 原链作为来源历史独立验证、标明范围；本地恢复动作只写允许的元数据 | 不拼接两条独立链、不改写既有历史；映射来源与本地结果的语义需决定 |

### 5.2 解密与密钥携带

候选 K1 是同平台上下文内保留现有 DPAPI 材料，适合受限本机恢复，但不能宣传跨机。候选 K2 是未来由用户持有的恢复凭据保护可携带密钥材料，到目标平台验证后重新保护；候选 K3 是逻辑导出受许可内容，在目标生成新密钥与 CK 后逐条重密封。K2/K3 均需独立密钥评审，确定恢复凭据丢失、错误、暴力尝试成本、撤销、内存清理及损坏处理；本文不挑算法/参数或创建明文根密钥文件。

K2 只换根包装不能消除旧包中的 CK；K3 可能为旧内容生成新 CK，若未先核原始删除范围，反而绕过旧墓碑。两者均不是遗忘约束的替代品。任何恢复工作日志、审计和错误提示不得携带密码、密钥、正文或原始端点凭据。

### 5.3 跨库身份与用途

未来需明确“同一个人”“同一条数据来源谱系”“同一份导入账号 namespace”三种关系。固定 `OWNER_PROFILE_ID` 仅为本地约定，不能证明这三者相同；不得从文件名、显示名或相同账号字符串猜身份。首次恢复/合并如何建立来源关系、原对象 ID 是否保留、旧证据及 CK 身份如何映射，都须在修改 schema 前决定。

行 ID、字段 AAD、CK 包装 AAD、evidence 引用必须一起核验。恢复后重新跑现有领域验证与受支持 rebuild；无法解引用的材料不得展示为有效证据。机器推断与用户纠正保持分离，不借迁移重算覆盖用户锁。导入旧数据的索引覆盖缺失继续明确显示，不能补造全历史去重。

建议未来恢复只交付数据，不恢复旧 E1 批准、采集同意、文件根许可、运行中 worker、自动研究同意或提醒的旧派发许可。此处是恢复入口的候选规则，不描述当前正常重启对已存配置的全部行为。来源变化后重新准备/确认，已有 unknown 的网络与通知历史保留事实，不自动重放；具体设置与偏好哪些可搬迁仍待逐字段决定。

### 5.4 本人备份与研究聚合分离

个人备份属于本地个人资料的受控保存/恢复；其中是否包含合法持有的 third/mixed 数据须单独定义，不因“本人”一词自动排除或授予第三人出网许可。研究输出另用研究许可、字段最小化和聚合规则；不得含可恢复 CK/DEK/KEK、原文或稳定个人身份索引，不得用个人恢复包转格式来绕过 RES-01 的逐行用途限制。

v0.1 继续研究预览且不落盘。后续设计需先解决档案轴派生许可、独立同意与缺测/截断说明，不能把当前预览的技术过滤直接当正式导出授权。即使研究聚合文件将来获准，也不用于还原个人库；两种入口、请求类型、预览、确认和测试应明确分开。本人备份同意不继承到研究或训练，研究同意也不授予备份内第三人正文出站。

## 6. 作者优先范围：原设备局部恢复（2026-10-19）

作者已选择设计优先覆盖“原设备仍保有最新删除状态的局部恢复”，随后授权主会话自行决定范围。主会话选择先限定 L1：仅 ciphertext 损坏，当前指针、原 nonce 与最新删除状态仍可信；无法建立前提则拒绝。源码可行性核于 `6f8f31f`，设计已独立只读评审，第 6.6 节补充 `83d96e1` 的有限实验。该选择不批准公开恢复实现，Goal 1/Q2/M1 的实施前置保持不变。

### 6.1 为什么只判断 live CK 不够

| 直接依据 | 当前事实 | 对局部恢复的约束 |
|---|---|---|
| `[V-source]` `soul-memory/src/service.rs::update/reseal` | 同一 Memory 的编辑复用 CK；新 seal 生成新 blob；旧密文仍留存，直到整单元遗忘 | CK 存活允许解密多个历史版本，不能代表当前字段内容 |
| `[V-source]` `soul-schema/src/common.rs::SealedText/field_aad` | 指针字段为 CK ID、blob ID、算法、AAD、subject、char_count、placeholder；不含 nonce 或密文字节长度；AAD 为对象行 ID 与字段名 | 完整当前指针比仅比 blob ID 更严格，但指针自身没有独立 nonce/内容版本绑定；char_count 不是新鲜度证明 |
| `[V-source]` `soul-memory::read→open_field→BlobStore::open→soul-store/src/store.rs::open` | 读取目标 blob ID 对应的 nonce/ciphertext，检查 nonce 长度 24，再用当前 CK 和指针 AAD 解密 | 该路径没有将候选 nonce 与可信指针 nonce 比较；不能把解密成功等同于最新版本正确 |
| `[V-source]` `store.rs::sealed_plaintext_bytes_for_field` | 另有读取预检核对象/字段/CK/subject、nonce 长度，并计算去掉认证 tag 后的密文字节长度；没有把 nonce 值存进 SealedText | 不能把这类行归属与长度核对描述成内容版本认证；恢复仍须另外固定可信上下文 |
| `[V-source]` `store.rs::content_key_destroyed`、`forget.rs::execute_forget_outcome` | 销毁 CK 与墓碑同事务，领域失效及正文清理同时处理 | 目标缺 CK、存在销毁记录、领域已忘或相关读取出错时均不可从候选补 CK；“不存在墓碑”不能代替全部准入条件 |

`[H]` 反例：Memory 从等长正文 V1 编辑为 V2，CK、对象 ID、字段 AAD 不变，blob ID 与 nonce 改变。若未来恢复逻辑允许用候选的旧 nonce+旧 ciphertext 填到当前 blob ID，下游现有 AEAD 读取可能接受 V1；等长 fixture 还会避开只比 char_count 的错误检查。这个推导针对**拟新增恢复逻辑的风险**，不是当前公开恢复功能的已复现 bug，亦非声称任意字段替换都能通过完整当前归属核验。

语义删除也属于此反例：用户通过编辑删去 V1 中一句话，并未整单元遗忘 CK；恢复不能因此把删去的话找回来。另一个反例是来源已失效但独立目标 CK 仍活着，live CK 不能恢复该来源的有效性、模板或旧批准。

### 6.2 最窄可试验损坏模型

`[T]` 候选 L1：**目标 SQLCipher 库仍可正常查询，当前 Memory/字段指针、sealed_blobs 的对象/字段/CK/subject/blob ID/原 nonce、最新删除与领域状态均保持可信，只有已明确定位的一条 ciphertext 载荷损坏。** 这是应用密封载荷损坏模型，不等同于 SQLCipher 页损坏、整库丢失或任意存储介质故障。真实故障如何可靠定位到该模型尚未决定；不能因库可打开或完整性检查返回正常就声称其他元数据未损坏。

L1 暂只评估修复当前已引用的一个密文载荷，不恢复对象、指针或依赖材料，不从旧备份导入 CK/KEK/DEK，不替换库、nonce、墓碑、审计、profile、用户锁或授权。候选数据是供核验的字节材料；目标当前行和当前领域状态才是准入依据。候选来源首片只取第 6.9 节本次正常成功读取时保留的原密文字节；旧文件输入后置，不凭相同 owner UUID、路径名或用户点选建立可信来源关系。

| 目标实际状态 | L1 候选处理 | 原因 |
|---|---|---|
| 当前 CK 可解封、无销毁记录、对象有效，当前全指针与原 nonce 可信且只 ciphertext 损坏 | 在满足后续核验条件后才可评估修复 | 只修载荷，保留当前语义状态 |
| 已忘对象、CK 已销毁或 CK 缺失；或 CK 存活与销毁表矛盾 | 拒绝；不补 CK、不删墓碑 | 无法把异常当许可，候选不提供删除权威 |
| sealed_blobs 整行丢失、原 nonce 损坏/缺失、当前指针损坏/缺失 | L1 拒绝 | 不能用包内旧 nonce 或旧指针自证当前版本 |
| 最新删除状态损坏、曾整体回滚、无法排除回滚或仅剩旧备份 | 拒绝内容恢复 | 仍适用原设计“两段历史同一输入”的不可知边界 |
| 当前字段已换 blob/内容、已取消引用或来源无效 | 拒绝该候选 | live CK 不代表旧语义仍有效；不新增历史可见性 |
| 当前载荷本来有效 | 不覆盖，按未来选定规则报告无需修复或拒绝 | 不借修复提供任意版本切换入口 |
| 权限、删除、对象、候选归属或存储读取失败 | 传播明确失败，目标不写入 | 不把查询错误当作“未忘/未变/允许” |

“最新删除状态仍可信”是本范围的**必要前提，不是现有库字段可以独立证明的结论**。至少要求：目标原根密钥/库身份与受管理持有期连续，目标删除与领域元数据从未随候选回滚；当前来源/对象引用、撤销和用户锁可完整读取；读取/提交与并发遗忘受同一存储协议保护。时间戳、最新文件名、有效 schema、墓碑表存在、审计链有效或当前 OS lease 均不足以单独证明没有历史回滚。不能建立此前提时保持拒绝，不新增 hash、baseline、全局 gate 或外部协调系统来掩盖缺口。

### 6.3 原来源、对象与 nonce 必须怎样对齐

`[T]` L1 的未来准入需要在目标读出并固定：当前对象/字段、完整 SealedText、原 sealed_blobs 的归属元数据与原 nonce，以及对象当前领域/删除状态。不能只接收 UI 提交的 CK/blob ID。候选 CK ID、原对象 ID、字段、blob ID、AAD、subject 等与目标逐项相同，不接受重新编号或重新分类；算法、char_count、placeholder 沿用目标。候选引用没有当前目标锚点，或声称来自另一库却没有已决定的来源关系，一律不在 L1 范围。

候选的 nonce 必须与目标保留的**原 nonce 值**相同；它不得写回或覆盖目标 nonce。AEAD 核验必须固定使用目标当前 CK、目标原 nonce 和由目标当前对象/字段确定的 AAD，且先核指针 AAD 与该值一致。只允许候选提供 ciphertext；即使候选附带一个能解开旧内容的 nonce，也不能采用它。载荷经现有字段限额、认证及 UTF-8/char_count 等必要核验后，仍不得把正文放到日志、审计或未确认预览里。

该候选依赖现有 AEAD 安全性、目标 nonce 可信且同 CK 下未被复用。若已观测到同 CK/nonce 的冲突历史，不能把任一可解密版本称为当前，L1 应拒绝；不能声称一份有限扫描能证明所有历史从未复用 nonce。本文不增加 nonce 表、摘要或 schema。原 nonce 也丢失的修复需求仍是另一待决范围。

证据关系只保留目标当前的 evidence/source 链。L1 不从包中重建或替换 evidence、导入 namespace、自然身份索引、用户纠正或 profile；缺失依赖就拒绝依赖该材料的展示/起草，不制造新证据。修复未受影响的独立目标不重启已失效来源，来源遗忘也不能误删独立目标或其有效用户值。

### 6.4 并发与旧结果

`[T]` 候选材料读取可在长 Session 锁外进行，但这一步不是写入许可。真正写入前，在**目标同一写事务**重新核对当前全指针、原 nonce、对象有效性、来源/证据依赖、CK 可用且未销毁，以及本次明确修复请求仍有效；当前载荷仍须满足已确定的损坏条件，若已有效则不覆盖。任何对象/nonce/指针/撤销变化都拒绝旧候选；即使后来改回同值，也不能自行恢复旧的一次批准。本轮第 6.9 节选择本请求私有持有与针对性失效、Session 串行确认和存储事务内复验；物理槽的具体接线仍由未来实施任务分配，不新增公开 API 名称。

候选最窄写集合只是当前那条 sealed_blobs 的 ciphertext 列，且目标行必须仍存在并精确匹配核验条件；不得用 upsert/put_memory 把旧整行、旧指针或旧 CK 写回来。并发方若先提交遗忘，则修复在同事务核对时拒绝；修复若先提交，后续遗忘继续删除该 CK/载荷并失效依赖。二者不能用跨事务“先查未忘、稍后写回”实现。其他连接/公开 API 的遗忘路径也须纳入试验，不能只证明 Session 内一种调用顺序。

取消、退出和已在途任务遵循现有真实物理 owner 规则，不提前释放槽。建议修复准备/确认使旧 held context、预览和单次批准失效，旧 UI 异步读取不能在修复/遗忘后回填正文；具体失效时机需后续决定，不能擅自覆盖当前正常读取行为。若已有 E1 实际发送，保留真实请求审计并按现有接收边界拒旧结果；不伪称网络已取消。

不覆盖目标用户纠正/用户锁、处理状态、profile 或授权；不从包恢复旧 E1 批准、采集同意、文件根许可、研究许可、通知派发许可。保留 unknown/已发送历史事实，不自动重放工作或重算成“已完成”。是否记录修复动作、用哪项既有审计 action，须先核白名单；不能为此擅加 schema 或把正文放进审计。

### 6.5 最小未来合成试验与下一步

完整矩阵未运行。第 6.6 节已先验证同 CK 的版本风险及原 nonce 的有限约束，第 6.8 节补充遗忘与载荷回填的两个串行提交顺序；实际并发协议仍未验证，没有实现公开恢复功能。测试内部可用临时 SQLCipher 的受控 SQL 构造损坏/候选，不能把测试 helper 描述为生产修复入口。

| 试验 | Given / When | 期望与反例 |
|---|---|---|
| L1-a 等长旧版本 | 同一 Memory 等长 V1→V2，CK 相同；保留 V2 当前指针，读取保存的两版本 nonce/ciphertext | 先控制验证原 V2 可读。候选旧 nonce+旧 ciphertext 在拟修复路径必须拒绝；记录现有 open 在受控重标替换下的实际结果，不预写“已复现” |
| L1-b 载荷单点损坏 | V2 指针、原 nonce、所有元数据保留，只改坏 ciphertext；提供原 V2 密文 | 固定目标原 nonce 后可认证正确候选并恢复 V2；不得改变指针、CK、领域 revision、用户锁、授权或审计历史；另验证截断、错误字段、错误 CK、subject 和 UTF-8/计数不符被拒绝 |
| L1-c 权威缺口 | 分别去掉当前 CK、原 nonce、当前指针或删除状态；另造“CK 存活但同时墓碑”矛盾 | 候选即使自带完整旧值也拒绝，目标不补 key/row/nonce；不能用缺失当未忘 |
| L1-d 遗忘与竞态 | 准备候选后，另一真实目标存储调用遗忘；以及提交修复后再遗忘两个顺序 | 前者拒绝旧候选；后者允许遗忘完整销毁；重启仍不可读。失败位置不能留下已忘对象的新 payload |
| L1-e 编辑与语义删除 | V1 含被用户删去的话，V2 已明确删除；当前 CK 仍活；另测准备后换字段/nonce/取消引用 | 不恢复 V1 或已失效来源；版本变化拒绝旧候选，等长内容不能绕过。已观测 nonce 冲突场景单独拒绝 |
| L1-f 当前用户与授权 | 当前纠正/用户锁与包中旧值冲突，存在旧 held context/批准/异步结果 | 核目标值不变，旧异步结果不回填，旧批准不可派发；独立数据不受误伤。该部分须由真实 Session 和未来独立桌面 handler/UI 各自验证 |

写路径只是未来任务分配建议：先考虑一个明确认领的 `crates/soul-store/tests/local_ciphertext_repair.rs` 合成实验文件；若要调用私有最窄核验，另由协调者选择受控单模块测试位置。生产可能涉及 `soul-store` 的只读候选读取/事务与 `soulcore` 的慢槽/确认，但本轮不认领 `store.rs`、Session、schema/锁或 IPC 热点，也不承诺无需新接口就可交付。根测试不能代替独立桌面 workspace；本轮不安排完整门禁。

主会话已接受 L1 仅 ciphertext 损坏、原 nonce 必须存续的设计范围；本轮第 6.9 节进一步限定为同一持有期正常读取保留的 `summary_ref` 原密文，不接旧文件。下一片先验证先验采集和事务内复验，Session 确认及旧结果另片验证。未知真实故障的准入仍未验证，不能识别前提时拒绝，不因范围已选定而自动放行实现。

初版补充只有窄源码与设计复核；后续有限实验见下节。没有访问真实库、密钥或导出，真实损坏识别与可信来源仍不能由实验推定。

### 6.6 实测：同 CK 旧载荷与当前 nonce（2026-10-19）

`[V-experiment]` 在干净 `83d96e12706c1b622dad60f1e00c2bc43d58c4b0` 上，以仓库外小程序调用真实 `soul-memory::create/update/read` 和临时 SQLCipher，使用合成 TestKeyProvider。V1/V2 等长，同 Memory、CK、AAD 和 char_count，blob/nonce 不同。真实 V1、V2 读取先作正控制，再用受控 SQL 改当前 blob 的载荷。

| 控制 | 实际结果 |
|---|---|
| 当前指针/归属不变，回填 V1 nonce + ciphertext | 真实 Memory read 返回 V1，证实未来恢复器不能只靠当前指针/live CK/长度判断版本 |
| 保留 V2 nonce 值，回填 V1 ciphertext | 精确拒绝为该 blob 的 `SealBroken` |
| 保留 V2 nonce 值，正确 ciphertext 单字节翻转 | 精确拒绝为该 blob 的 `SealBroken` |
| 还原 V2 原始载荷 | 重新读取 V2 |

每步比较完整当前 Memory（含指针）、blob 的 CK/对象/字段/subject 归属、包装 CK 字节、删除状态和完整审计记录，并验证审计链；均保持。夹具的 SQL 同时 SET nonce/ciphertext，固定 nonce 控制写回相同值，因此只证明 **nonce 值保持**，不是生产“仅写 ciphertext 列”的验收。

实际命令：`cargo run --manifest-path E:\Project\Soul-checks-20261019-continuation\local-recovery-experiment\Cargo.toml --target-dir E:\Project\Soul\target --locked --offline`。18:50:00–18:50:33（UTC−07:00）退出 0，**17 个布尔断言成立、4 组载荷控制完成**，不是 17 个产品测试。Windows / Rust 1.83，dev unoptimized、debug=0、incremental=0、jobs=4，复用现有静态 OpenSSL；根 target 路径不变。运行后仓库仍干净。

外部锁通过复制根锁后离线 metadata 解析保留已有版本；独立复核外部锁及 metadata，除实验自身外，各依赖包版本均存在于根锁，差集为空。这不声称独立 crate 与整个 workspace 的 feature 组合相同。初轮离线重新解析产生 31 个同名依赖版本差异，虽运行退出 0，也仅保留为探索记录，没有代替最终对齐版本实验。

源码与证据位于仓库外 `E:\Project\Soul-checks-20261019-continuation\local-recovery-experiment\`：`Cargo.toml`、`src/main.rs`、`Cargo.lock`、`metadata.json`、`dependency-alignment.json`、`run.log`、`result.json`；初轮记录为 `initial-unpinned-*`。源码与最终日志已独立只读复核，无阻塞发现；输出仅固定断言名、布尔与计数，没有正文、标识、密钥或底层错误。未修改生产源码、仓库锁或 schema。

这是串行受控故障，不是公开恢复器的已复现缺陷，也不是完整 L1-a/b 或 R1–R15 验收。未验证真实损坏识别、来源与删除权威可信性、遗忘/编辑竞态、重启、用户锁/授权失效、只写 ciphertext 的生产事务或原生桌面行为；有限成功不能让 L1 实施自动变为 READY。

### 6.7 L1 范围选择与条件化准入

按作者授权，主会话决定优先收敛原设备、原密钥、仅 ciphertext 的 L1；不做整库 replace/merge、重新编号、导入 CK、跨机密钥携带或研究用途。这是当前设计选择，不使 DATA 正式契约生效。当前尚无已实现、验证的**未知真实故障 L1 准入流程**，本轮不启动公开恢复；具备可信先验和提交时复验的条件化 L1 仍可继续设计，不否定一般恢复能力。

第 6.6 节支持“固定可信原 nonce 会约束候选”，不能从未知错误推断“只有 ciphertext 损坏”。AEAD 失败不能区分 key、nonce、AAD 或 ciphertext 哪一项受损；另一个字段可读、nonce 长度正确、char_count 一致、SQLCipher 可打开，都不足以独立确认当前字段的原 nonce 和版本。OS lease 只表明合作进程当前持有关系；合法旧审计前缀、mtime、原设备/密钥和包内墓碑也不能补出丢失的后来遗忘事实。

威胁模型沿用 [SECURITY](../../../SECURITY.md)：防御同机非管理员进程、恶意导入、恶意端点和误操作代理；不承诺管理员、内核恶意软件或物理取证防护。不额外要求证明系统中没有任何未知修改，不把管理员级防回滚增加为产品前置。

“先验目标”只指损坏前正常成功读取取得的本次字段原值，不是新增证明文件、baseline 或持久化表。

| 候选依据 | 可以支持什么 | 当前限制 |
|---|---|---|
| 正常读取后私有内存保有全指针、对象/字段归属、原 nonce 与对应原字节 | 为本次字段提供独立于损坏载荷的版本上下文，原字节可直接比较 | 必须对本次对象、CK、来源、删除及授权状态的相关变化失效或复验；组合流程尚未实现、验证 |
| 出错后才从损坏行取得 nonce/指针 | 当前能查询到这些值 | 不能自己证明自己未坏，不作为损坏前先验 |
| 当前 DEK 可打开的旧文件，或重启后新建的快照 | 部分可读性、当前可见状态 | 不能单独证明同来源/当前版本/删除新鲜度，也不能沿用旧持有期的先验 |

后续设计优先复用既有可用版本、完整指针、原 nonce、事务及授权代次，只处理**本次对象/字段/CK/来源/删除状态相关的受管变更**。目标编辑、来源失效、遗忘、撤回或本次确认失效时，旧先验失效或重新核验；无关对象的正常写入不应强制拒绝本次修复。不预设全局 observer，也不要求追踪所有写入口的完整历史。

| 请求或状态 | 条件化 L1 的设计判定 |
|---|---|
| 可信先验及本次正常读取保有的原密文存在；当前相关状态可读且提交时一致 | 可进入第 6.9 节合成验证；不等于现有公开入口已接受，不必先解决全损/跨机等范围 |
| 仅认证失败、库可开、live CK 或 ID/长度相同 | 不凭这些信息准入，不试写 nonce/key 来寻找能解开的组合 |
| nonce、全指针或本次删除状态缺失、不明、矛盾 | 拒绝；不由旧包补前提，不把读取错误当未忘 |
| 相关编辑/来源失效/遗忘/撤回/确认代次变化 | 拒绝旧候选；能否重新准备取决于当前状态，独立有效数据保留 |
| 重启/替换后只有旧先验，无法重建本次可信上下文 | 拒绝沿用旧先验，不把 lease 或新快照当历史连续性证明 |
| 要求写 CK、nonce、整行、profile、用户锁或研究许可 | 超出 L1，拒绝，不借修复作版本回退或用途升级 |

候选认证固定使用可信目标 CK、原 nonce 和目标对象/字段 AAD；仍依赖既有 nonce 不复用、CK 未泄露的密码学前提，成功不替代版本、删除和授权复验。真正写入继续遵守第 6.4 节：同事务核全指针/原 nonce、CK/墓碑、相关依赖和载荷仍损坏；Session 串行边界核本次确认/授权代次。遗忘先提交就拒绝修复，修复先提交后续遗忘照常销毁；旧异步结果不回填正文或恢复批准，已发请求/unknown 历史如实保留。

下一步只需在正式阶段允许后验证这个有限组合：正常读取建立先验、相关编辑/遗忘/撤回使其失效、提交时复验、重启拒旧及异步结果拒旧。第 6.6 节未覆盖这些结果；无法建立上述前提的具体请求保持拒绝，不为使设计变为 READY 新造 hash、schema、baseline 或 gate。

### 6.8 实测：遗忘与载荷回填的两种提交顺序（2026-10-19）

`[V-experiment]` 干净 `b22b7becdde0f558f8cbdf0a352291b4aed23bd4` 上，在两个 fresh 临时 SQLCipher 库分别执行 L1-d 的有限顺序控制。使用合成 TestKeyProvider、真实 Memory 创建/读取和既有 `soul_memory::forget_with_outcome`；该公开 caller 内部执行存储遗忘事务，再追加既有 `ForgetExecute` 审计。没有实验手写审计或生产恢复器。

每条轨迹先创建目标及独立 Memory，确认两者可读；保存当前 summary 指针、原 nonce、归属和包装 CK，仅翻转目标 ciphertext 的一个字节，真实 Memory 读取精确返回对应 blob 的 `SealBroken`。通过另一 SQLCipher 连接的事务执行 `UPDATE sealed_blobs SET ciphertext=... WHERE blob_id=...`，不 upsert、不写 nonce、不补 CK。当前权威和正确候选来自已知合成 fixture，并非从未知真实故障推断。

| 提交顺序 | 实际结果 |
|---|---|
| 先公开遗忘，再尝试回填原 ciphertext | 遗忘回执确认 1 Memory / 1 CK / 2 blobs，审计 `Recorded`；旧指针精确拒绝为 `ContentKeyDestroyed`；随后 UPDATE 为 **0 行** |
| 先回填原 ciphertext，再公开遗忘 | UPDATE 为 **1 行**；原 nonce、blob 元数据、CK、完整 Memory 与审计保持，真实读取恢复成功；随后同一公开遗忘正常销毁 |

两序结束及显式 drop 两个连接后重开，均检查：旧指针精确拒绝、目标 CK 缺失且有销毁标记、Memory 为 Forgotten、原 blob 和该 CK 下全部 sealed_blobs 均为零；独立 Memory 仍可读。原审计前缀保持，恰好增加一条既有 `ForgetExecute`（Allowed / ROUTINE / 精确 subject / items=1），链验证通过，重开后的审计逐项相同。

实际命令：`cargo run --manifest-path E:\Project\Soul-checks-20261019-continuation\local-recovery-experiment\Cargo.toml --bin delete_order --target-dir E:\Project\Soul\target --locked --offline`。19:35:38–19:35:48（UTC−07:00）退出 0，**29 次布尔断言求值通过、2 条顺序完成**；日志另有两条完成标记，不把它们算成产品测试。源码与运行前后仓库状态均为同一 clean 候选；外部依赖沿用第 6.6 节对齐的锁，仓库锁未改。Windows / Rust 1.83、dev unoptimized、debug=0、incremental=0、jobs=4，复用既有静态 OpenSSL；在本候选完整 G-W 结束后串行执行。

外部证据在同一 `local-recovery-experiment` 目录：`src/bin/delete_order.rs`、`delete-order-run.log`、`delete-order-result.json`，输出仅固定名称、布尔与计数。最终源码和运行证据已独立只读核验，无阻塞发现；再次核对外部锁与根锁，除实验自身外依赖包版本差集为空，不代表 feature 组合相同。

本实验验证两个串行提交结果，并未同时运行两个事务，也没有实现生产修复的事务内指针/nonce/来源/许可复验。因此不是完整 L1-d、任意并发恢复或 DATA-02 通过。未检查 `outcome.cleanup`，不声称 WAL 物理清理完成；未知损坏准入、真实删除权威、取消/旧批准、进程崩溃、UI 旧结果及跨机均未验证。正式实施前置不变。

### 6.9 本轮 L1 设计选择与下一片验收（未经运行）

`[T-design]` 主会话确认本节收敛范围，并转达独立只读规格/质量审查无阻塞；本次据评审明确首片拒绝未支持的关联来源。这仍是未实现、未运行的设计，不产生新恢复权限。第 6.6 / 6.8 节的原始实测范围与限制保持，不能作为本节组合流程的通过证明。

**首片对象与材料。** 只选一条当前 `SoulMemory.summary_ref`，字段名取现有 `soul_memory::draft::SUMMARY_FIELD = "summary_ref"`；不同时修 title、Event 或多个 blob。现有读取链为 `Session::memory` → `memory_commands::detail/read` → `soul_memory::read` → `BlobStore::open`。未来先验采集必须在这一正常读取成功的同一存储快照中，取得并私有保有完整 Memory、summary 全指针、blob 的对象/字段/CK/subject 归属、原 nonce、原 ciphertext 及下表本次依赖。只保留一个显式目标，新的目标替换旧持有；不做所有正常读取的后台缓存，不另保留明文或裸 CK。先验不持久化、不出 IPC、不写日志/审计；取消、失效、结束持有期时释放其原字节。

`[V-source]` 核于本轮起点 `5821f29`：`SoulMemory` 没有独立 revision；`MemoryStore::get_memory` 返回领域值，`BlobStore::open` 只返回解密字节，不返回 nonce/ciphertext。`sealed_plaintext_bytes_for_field` 只预检归属及长度；不能据此声称现有读取已原子采集先验。`SqlCipherStore::transact` 已使用 `BEGIN IMMEDIATE`，可复用事务原则；是否增加私有采集/核验函数以及测试放置位置，由下一片任务明确认领，不先改公共 trait 或 schema。

选择原 ciphertext 直接按字节比较和回填，既不重新 seal，也不接受另一份“解密后相同”的密文。原 nonce/全指针仍在而原 ciphertext 已不在私有持有中，就拒绝本次请求。旧备份、旧文件、重启后快照的读取与来源认证全部后置；无需为首片设计只读旧库打开、格式升级或跨库映射。只有认证失败而无上述损坏前先验的真实故障仍不准入。

**依赖与拒绝矩阵。** 首片 N1/N2 只接受 `source_event_ids` 和 `evidence_ids` 均为 None 或空集合的 Memory。`[V-source]` 普通 `soul_memory::read` 只读取 Memory 及其密封字段，不解析完整来源依赖；`selection.rs` 对任一非空集合直接返回 `UnsupportedLinkedSources`。因此正常 read 成功不能当作来源/证据依赖核验成功：先验采集和事务内复验均须明确拒绝这类未支持关联链，不在首片额外实现 resolver。读取失败或悬空引用不得变为空集合；扩大为有关联来源的恢复须另行设计并验证。

| 本次依赖 | 准备时保有 / 提交时复验 | 变化或异常时的行为 |
|---|---|---|
| 持有期与请求 | 本次 Session/物理库持有期、单一 Memory/summary 目标、本请求确认身份及是否已消费 | 取消、替换选择、撤回确认、Session 结束、重启/库替换均销毁旧持有；重新同值选择不复活旧确认 |
| 目标 Memory | 完整当前领域值，包括两字段指针、CK、forget_state、source_event_ids/evidence_ids 与内容主体标记；只允许 Active | 目标任一编辑或语义删除使旧请求失效；指针/引用/主体/类型不符、PendingForget/Forgotten 或行缺失均拒绝，不 put_memory |
| 当前 summary blob | 完整 SealedText、由 memory_id 和 SUMMARY_FIELD 得到的 AAD、精确归属与原 nonce | 全指针、nonce、归属或 AAD 不符/缺失/读取错误拒绝；长度相同不能放行；不写 nonce、指针或整行 |
| 目标 CK 与删除状态 | 当前包装 CK 及包装 nonce 保持、可解包、未销毁；同时读取销毁记录，不能仅用 has_content_key 的 bool 代替可报错查询 | CK 缺失、变更、无法解包、有销毁记录或 live/墓碑矛盾均拒绝；不调用 ensure_content_key 补 key，不导入候选 CK |
| 实际 source/evidence 依赖 | N1/N2 在采集和提交时均核两集合为 None 或空，保留完整 Memory 比较；关联链支持后置 | 任一非空集合直接拒绝，包括普通 read 可读但来源有效、已撤销、缺失或悬空的情况；准备后新增引用同样拒绝，不调用新 resolver 或从原字节修复依赖 |
| 当前 ciphertext | 与私有原字节比较，再以固定当前 CK/原 nonce/目标 AAD 认证；原字节自身须认证且符合字段限额、UTF-8/计数 | 当前原样或已可正常认证时不写；只有当前精确认证失败且其余前提保持，才允许进入受控回填；其他错误拒绝 |
| 无关写入 | 未进入上述依赖的另一 Memory/来源、独立 profile 或审计追加 | 单独发生时不使本请求失效；不以全库计数、审计 tip、mtime 或全局 draft_revision 变化拒绝 |

针对本次对象的受管编辑/来源撤销，应在其 Session 串行入口使本请求失效；即使操作后来回到同值，也不得恢复已失效确认。现有 `Session::edit_memory/write_memory/correct_axis/set_voice` 等会调用较宽的 `invalidate_drafts`，故不能把现有 `draft_revision` 原样当成本请求的唯一有效性条件。选择本请求持有中的相关依赖与失效标记，不增全局 observer、所有对象的代次表或持久 revision。实施前只需核对这些**实际相关受管入口**，不要求建立全库写历史。

跨连接复验只能观察该事务快照中的实际领域值/指针/nonce/CK/删除状态与已有 revision；不能从值相等推断期间绝无 ABA。现有 Memory 正文编辑会重新 seal 并生成新 blob 指针，遗忘会销毁 CK，这些变化可定向构造；同值编辑、来源撤销后重建、未经过 Session 的写入须作为反例分别记录。首片不承诺识别任意绕过受管入口的历史回滚，也不把管理员级防回滚或全历史 ABA 证明加成前置；若某个实际受管相关入口能保留旧确认而绕过本设计，先修其请求失效，再谈公开接线。

**提交顺序。** 先验与原字节可供锁外核验，但不能持有 store 锁回调 Session。最终确认按现有调用方向串行取得 Session，再取得其 store guard，再进入 `SqlCipherStore::transact` 的 `BEGIN IMMEDIATE`；没有旧文件连接或第二把库锁。Session 在此边界核本请求身份/失效状态并消费本次确认；事务按表复验全部持久依赖，确认当前载荷仍是所选损坏状态，随后只执行目标既有 `sealed_blobs.ciphertext` 的条件 UPDATE。条件包含精确目标/归属/原 nonce 和本事务刚观察到的损坏 ciphertext，受影响必须恰为 1 行；0 行或错误整次回滚，不 upsert。事务内真实读取恢复后的 summary 并核字段约束，提交后才返回成功；不改领域值、用户锁、授权或原审计历史。

`BEGIN IMMEDIATE` 串行化合作写连接，不能用“事务外先查未忘，稍后 UPDATE”替代。遗忘/编辑/相关来源变化先提交，修复随后复验拒绝；修复先提交，后续编辑正常产生新指针，后续遗忘照常销毁该 CK 的全部 blob。写锁争用、事务拒绝或已知回滚不自动复用已消费确认；进程中断或提交结果不明时销毁私有持有，重开只观察真实当前状态，不能靠旧请求自动重试。这里不新增持久修复回执/表，也不将第 6.8 节串行 SQL 回填当作该事务协议已验证。

Session 层未来需要保证本次确认与取消的先后可判定：取消先进入串行边界则拒绝；提交已完成后取消不能撤销既成写入。若存在物理异步任务，槽只在真实 owner 结束后释放。相关 held context、旧批准和 UI 读取结果按本次依赖失效，失败或修复成功均不复活旧 E1 批准/来源用途；独立用户有效值保留。修复不产生新的出网用途，也不将已发请求或 unknown 历史改成未发送。

**下一片及其退出证据（均未运行）。** 正式实施前置仍独立满足；下一片优先是单模块、测试专用的临时 SQLCipher 合成验证。路径须由主会话另发任务认领：优先考虑 `crates/soul-store/tests/local_ciphertext_repair.rs`；私有连接/函数不可见时，改为明确指定 store 内单模块测试位置，不为测试暴露生产恢复 API。

| 片 / 执行层 | 必须实际执行的结果 | 不由该片签发的结论 |
|---|---|---|
| N1 加密存储，下一片 | 在同一快照正常读取并保有 summary 原字节；仅破坏 ciphertext 后回填并真实读取；比较完整 Memory、归属/nonce/CK/审计均保持；原样/可读载荷不覆盖；错误/旧密文、nonce、字段/CK/subject、限额和文本约束各拒绝；两种非空关联集合分别验证即使正常 read 成功仍拒绝采集/提交 | 不证明未知真实故障已能自动分类，不证明 Session/UI 已持有或确认，不实现关联链 resolver |
| N1 事务及跨连接 | 真实事务内复验；在各复验/UPDATE/提交前失败时零残留；用受控屏障让两连接交错编辑、来源变化、遗忘和回填，记录锁争用及最终提交顺序；重开后已忘 CK/blob 仍缺失、独立 Memory 可读；无关写入正控制仍可修目标 | 不能只重跑第 6.8 节两条串行 SQL；不声称任意历史 ABA、WAL 物理清理或进程崩溃窗口已验 |
| N2 Session，后续片 | 沿真实 Session 采集与确认边界，测相关编辑/撤回/同值返回仍拒旧确认、独立写入不误拒、一次确认不可重放、取消顺序、旧 held context/异步结果拒绝；drop/open 后旧先验不可用；非空 source_event_ids/evidence_ids 的 Memory 以及准备后新增引用均拒绝 | store helper 或普通 read 成功不代表来源依赖、授权/物理槽通过；不实现关联链 resolver，不授予生产恢复权限 |
| N3 Tauri IPC / React，后续片 | 若未来决定公开接线，独立桌面 workspace 验真实 command/确认/重启；React 验目标切换、卸载、重试与迟到结果不回填，显示实际失败/unknown | 根 workspace 不覆盖桌面；UI 状态不是持久删除或授权权威 |

N1 仅合成 fixtures、临时库和测试凭据，不需要网络；后续拒绝出网观察若确有需要，仅使用受控 loopback mock。Rust 纯算法沿用既有算法测试，不承担恢复认证证明。测试 target/过滤名和执行命令须在实际任务落位后由主会话安排，不编造尚不存在的可执行命令；本轮构建、实验及门禁全部未执行。公开入口所需产品许可与审计 action 白名单仍须另行确认，不能借本节新增 action/schema 或静默落盘正文。

## 7. 决策清单

以下区分本轮已收敛的 L1 有限设计与后置问题；不把全部跨机/整库/研究决定变成首片 L1 的前置，也不授权实现者自行补默认值。

| 问题 | 必须选定的范围 | 未决定前的候选行为 |
|---|---|---|
| DQ1：优先恢复哪种故障 | L1 首片选择本次正常成功读取私有保有的 Memory summary 原密文，仅修当前 ciphertext；具体采集、拒绝矩阵和顺序见第 6.9 节 | N1 存储合成验证见第 10 节；未知真实故障准入未验证，不接旧文件或创建恢复入口 |
| DQ2：删除权威由谁保有 | L1 在同一持有期按第 6.9 节复验当前相关 CK/删除/领域依赖，Session 请求针对性失效；重启拒旧先验；跨启动独立权威后置 | 无法建立本次前提则拒绝；包内删除表不作最新权威；N1 存储交错见第 10 节，N2 请求生命周期仍未验证 |
| DQ3：首版是否只 replace | L1 仅修当前载荷，不 replace/merge；整库切换与合并后置 | 不提供自动 merge/upsert 或活动目录覆盖 |
| DQ4：密钥可携带方式 | L1 保留原设备/原密钥，不导入旧 CK；跨机 K2/K3 后置 | 不把 DPAPI blob 当跨机包，不输出明文根密钥 |
| DQ5：跨库来源身份 | 独立库识别、同人关联、旧 ID/AAD/CK/引用映射、历史无索引处置 | 不根据固定 owner UUID、名字或路径建立关联 |
| DQ6：搬迁字段与许可 | 数据/偏好/授权/操作状态各自去留，第三人数据保存范围 | 不恢复运行时许可与单次批准；具体数据字段尚无白名单 |
| DQ7：正式研究输出 | 可用字段、证据来源许可、独立同意、缺测与截断 | 继续现有只预览，研究落盘不由 DATA-02 自动开启 |
| DQ8：备份生成与切换寿命 | 活动库快照、包完整写入、孤儿临时文件、取消、重启判定 | 未完成文件不发布，不以缺失回执判定未提交；细节需实施任务明确 |

## 8. 未来验收安排（全部未运行）

以下是待对应选择确定后细化的 Given/When/Then，不是新增门禁。只用合成 fixtures、临时 SQLCipher 库与测试凭据；涉及平台密钥用隔离测试账号/机器，未经授权不读取真实账户密钥。网络原则上不需要；若需观测拒绝出网，仅用受控 loopback mock。

| 编号 / 层 | Given | When | Then |
|---|---|---|---|
| R1 存储迁移 | 每个明示支持的旧 schema 合成库及实际旧字段/索引缺口 | 升级，分别在事务前/中/提交边界失败 | 迁移领域数据、DDL 与 schema stamp 的逻辑状态为完整旧态或完整新态；不承诺迁移前 WAL/pragma 设置后文件字节不变；不假称补出旧 external ID/历史遗忘，失败边界逐项记录 |
| R2 存储兼容 | 较新或非法 stamp 的合成库 | 尝试读取/恢复候选 | 拒绝且源与目标不被改写，不静默建空库或改 stamp；直接比较实际文件/行内容，无新摘要机制 |
| R3 加密存储 | 合法包及错误凭据、损坏封装、截断/替换内容 | 准备恢复 | 不交付任何正文/密钥，活动库与现有平台密钥不被替换；错误只含固定代码和必要计数 |
| R4 一致备份 | 有未 checkpoint WAL 及并发提交的临时库 | 使用未来选定备份 API | 得到一个可解密、一致的提交快照；不存在主库/CK/领域行来自不同时间点的结果 |
| R5 遗忘正控制 | 同一来源的 B0，随后当前库遗忘 M，且可信删除状态仍存续 | 受限恢复 B0 | M 正文及已销毁 CK 不重生；依赖 M 的旧有效性、预览/模板记录和单次许可不得恢复为可用。未受遗忘影响的来源与独立数据保留；重新准备仍须通过当前来源、版本和许可核验 |
| R6 遗忘不可知边界 | 两段历史仅剩完全相同 B0，一段曾发生后来遗忘 | 在没有独立最新删除状态的环境请求完整恢复 | 拒绝超出承诺的内容恢复，明确原因；不得把两次成功恢复作为“未重生”通过 |
| R7 重编号反例 | B0 含 M/K，可信删除状态已撤销原 M/K，候选导入试图换 UUID/CK | 逻辑恢复或合并 | 在重封装/展示前按原来源验证并拒绝；新编号不能洗去撤销历史；无法映射则拒绝 |
| R8 历史缺口 | 无历史墓碑/索引覆盖的受支持旧库 | 准备恢复 | 明确不能证明的范围并按已选策略拒绝/限制，不凭 schema 升级伪造删除历史 |
| R9 身份冲突 | 两个合成库有相同固定 owner UUID，来源关系未确认 | 请求 merge | 不自动合并人物/证据或覆盖用户锁；支持时须完整验证明确映射，否则拒绝 |
| R10 平台密钥 | Windows A 下新建合成 DPAPI 包 | A 本上下文、B 隔离账号/机器分别打开 | 分别记录真实成功/拒绝，不能用 TestKeyProvider 成功代替 DPAPI 跨机验收；K2/K3 另验 |
| R11 Session | 目标存续 worker、未消费批准、采集同意及旧通知/unknown 历史 | 准备、切换、进程直接退出后再开 | 等物理 owner 结束才切换；旧批准/同意不复活、不自动重放 E1；未知历史保持真实 |
| R12 Session/引用 | 合成用户锁、机器值、完整/损坏 evidence、来源遗忘 | 恢复后详情/rebuild/起草 | 用户有效值与机器值不混同；失据拒用，只有可解引用且用途有效的内容可展示/起草 |
| R13 研究 | 混合 self/third/mixed、research deny、来源不许可的轴与独立研究同意缺失 | 本人备份及研究各入口 | 个人备份不授予研究许可；沿用当前主体准入，third/mixed 均排除；研究拒绝未获准项，不携密钥/原文；缺测不填零 |
| R14 IPC/React | 已决定的公开 command、预览，准备后来源/目标/选择变化 | 确认、重试、取消、卸载、旧异步结果到达 | 精确核对候选与目标版本，旧结果不执行替换；界面显示真实未开始/处理中/已提交/unknown/拒绝，不能只验返回文案 |
| R15 文件切换/崩溃 | 选定 Windows 暂存/切换方案及合成库/密钥组合 | 在每个实际多文件切换窗口进程死亡 | 可判断落在哪个有效组合；不把旧 CK 与最新删除状态错配；后续遗忘后不能恢复旧回滚副本 |

根 Rust 纯算法测试只负责已有算法不被迁移适配改写；加密、恢复与遗忘由 store/Session 实测负责。Tauri command 验证须在独立 `apps/desktop/src-tauri` workspace 执行；React 负责交互竞态和展示，不作为持久授权或删除权威。具体 cargo/pnpm 命令须在实施文件与 API 分配明确后由协调者安排，不能编造当前尚不存在的测试 target。

## 9. 实施拆分建议与交接

本节只是未来拆分建议；不把设计评审等同于实施 READY，不认领下列代码。

L1 单独按第 6.9 节推进：本轮有限选择和依赖/拒绝矩阵已交独立只读规格/质量审查，并据反馈明确首片关联来源拒绝边界；在正式前置允许时另发 N1 测试专用任务，根据实际失败与定向结果再分配 N2 Session，公开产品许可成立后才讨论 N3。当前只交付设计；N1–N3 的源码路径、Session 热点 owner 和实际测试命令均待单独任务认领，不由文档变更隐式授权。

下表保留更广 DATA 能力的后续拆分，其中旧格式、整库、跨机与研究选择不阻塞已经限定的 L1 设计或其获准的合成验证。

| 阶段 | 拟交付 | 接入点与独占关系 | 开始条件/退出证据 |
|---|---|---|---|
| P0 决策收敛 | 当前先收敛 DQ1–4 的 L1 必需部分，见第 6.9 节；DQ5–8 及更广恢复另行收敛 | 主会话文档 owner；一次 DATA-01 能力规划，不生成第二套状态系统 | 本轮 L1 已独立只读规格/质量审查，组合验收未运行；Goal 1/Q2/M1 实施前置仍独立满足 |
| P1 兼容与合成实验 | 真实旧格式样例、版本支持矩阵、R1/R2/R6/R8 反例 | `soul-store`/`soul-schema`，新增测试路径由任务卡限定 | 先实测反例和接受范围，再决定是否改接口；不借样例修改既有安全断言 |
| P2 删除与密钥方案 | 选定删除状态存续方式与 K1/K2/K3，平台实验证据 | `keys.rs`、`forget.rs`、schema 都是敏感路径，串行分配；独立密钥评审 | R3/R5/R7/R10 证明所选有限承诺；无法证明则保留拒绝 |
| P3 DATA-02 核心 | 一致备份、隔离验证、可判定切换与崩溃协调 | `soul-store`、`soul-memory`、`soulcore`；Session/锁顺序单 owner | R4/R11/R12/R15；schema/锁/依赖变化只按明确新任务交接 |
| P4 桌面入口 | 分离的本人备份/恢复预览、确认、取消与状态 | Tauri 注册/IPC 类型串行；React 独立限定路径 | R14 与真实 Windows 文件行为；根测试不能替代独立桌面 workspace |
| P5 研究输出 | 单独研究许可与聚合导出设计、实现任务 | `research_preview`/schema/新导出路径另发任务，不能由恢复实现者顺手完成 | RES-01 张力已处理、产品允许落盘、R13；无许可继续仅预览 |

初版进行了权威与源码可行性核查，后续第 6.6 / 6.8 节运行了外部有限设计实验；没有实施公开恢复/迁移或运行其完整验收，没有 DPAPI 跨机、真实数据/密钥读取或外部端点调用。源码事实、实测对照、逻辑反例与未来验收严格区分；文档结构和有限实验通过不证明恢复能力。

上述为 N1 认领前的交接记录；2026-10-20 已按 D102 分配测试专用 N1，实际结果见下节。范围外的跨机、整库与研究问题继续后置，生产前置保持；本页不将设计评审或 N1 合成验证记为 DATA-01 契约生效或 DATA-02 已实施。

## 10. N1 测试专用存储验证（2026-10-20）

执行起点为 `codex/soul-rebuild-20261019` @ `6a56d852d23a051c7c4e9845642791295c541105`，候选为 dirty；已有配置与文档整理保持。D102 将本片提前为合成质量预备，主线程统一执行测试，子 Agent 只写认领代码，另有独立只读评审。

代码落位为 `crates/soul-store/src/local_ciphertext_repair.rs` 及其测试专用子模块，`lib.rs` 只作 `#[cfg(test)]` 注册。这样可使用现有 crate 内存储连接，不新增公共恢复 API、依赖、schema 或生产行为。`soul-store` 没有 `soul-memory` 依赖，本片实际复用 `MemoryStore` / `BlobStore`、SQLCipher 事务、现有加解密与遗忘；不声称调用了 `soul_memory::read`。字段形状由已有 Memory schema 核验，明文字节预算由合成测试显式传入，UTF-8 和 char_count 分别验证；此预算不是新的产品默认值，也不证明 `SelectionLimits` 的生产限额。

首个红测已实际运行：

```pwsh
$ErrorActionPreference = 'Stop'
cargo test -p soul-store --lib local_ciphertext_repair::n1_restores_only_corrupted_ciphertext_through_real_store --locked --offline
if ($LASTEXITCODE -ne 0) { throw 'N1 定向测试失败；按记录区分预期红测与异常失败' }
```

编译成功后 **0 passed / 1 failed**，Cargo 退出 **101**；失败点为正常 fixture 已可读后的 `capture normal snapshot: Backend("N1 prototype not implemented")`。这是未实现测试原型的预期失败，不是已复现的生产恢复缺陷。编译 18.26 秒、测试 0.30 秒。原始 `n1-red.log` / `n1-red-exit.txt` 在仓库外 `E:\Project\Soul-checks-20261020-n1-val\`，同目录 `env.ps1` / `environment.json` 记录 Rust 1.83、Windows MSVC、既有静态 OpenSSL、jobs=4、DEV/TEST DEBUG=0、incremental=0；未覆盖 `CARGO_TARGET_DIR`。

### 原型与实际覆盖

最终新增两个测试专用文件：`src/local_ciphertext_repair.rs` 和 `src/local_ciphertext_repair/tests.rs`，共 **11 项测试函数**，其中若干为独立参数化反例。采集/修复复用 `SqlCipherStore::transact`；Held 私有、按值消费，不实现 Debug/Serialize/Clone，原密文及包装 CK 由 `Zeroizing` 持有；正常读取的明文只作瞬时验证。生产模块除 `lib.rs` 的 `#[cfg(test)]` 注册外未改动。

实际执行证明：受控损坏后仅条件回填目标 ciphertext；完整 Memory、归属、原 nonce、包装 CK 和原审计保持；原样或当前仍可认证的载荷不写；两种非空关联集合在采集及提交分别拒绝；依赖变化、旧/错误密文、预算/UTF-8/字符计数异常拒绝；复验后、UPDATE 后、提交前故障及条件 UPDATE 未命中均回滚且核对存储零残留。

两个真实连接分别覆盖 Edit、Source、Evidence、Forget、Unrelated 五种变更的两种提交顺序，原日志逐项输出实际锁争用与提交顺序。修复先提交的轨迹在真实修复事务内令另一连接写入并观察 `locked`；变更先提交的轨迹用额外持锁 fixture 观察竞争，释放后让变更先提交，再一次性消费 Held 复验。后一种轨迹不声称忙锁发生于一个已消费的修复请求，也不复用失败后的 Held。遗忘两种顺序均重开核对 CK/blob 缺失、独立 Memory 可读；Unrelated 正控制允许目标修复。

### 最终开发验证与独立评审

以下均由主线程在同一 dirty 源码候选上实际执行；日志位于上述仓库外目录，每条配套同名前缀的 `-exit.txt`。先验红测与重复绿测不累加成新增用例数。

| 实际命令 | 实际结果 | 日志 |
| --- | --- | --- |
| `cargo test -p soul-store --lib local_ciphertext_repair --locked --offline -- --nocapture` | 11 passed / 0 failed，退出 0；编译 17.14 秒，执行 1.47 秒 | `n1-green.log` |
| `cargo clippy -p soul-store --lib --tests --locked --offline -- -D warnings` | 退出 0，18.55 秒 | `n1-clippy.log` |
| `cargo test -p soul-store --lib --test conformance_real --test forget --test forget_scope --test malformed_nonce --test no_plaintext_at_rest --locked --offline` | **60 + 4 + 7 + 2 + 2 + 2 = 77 passed**，0 failed，退出 0；60 项 lib 中已包含新增 11 项 | `n1-final-regression.log` |
| `cargo fmt --all -- --check` | 最终退出 0；仅新增文件的初次格式检查曾退出 1，随后按格式输出用 apply_patch 修正，无整仓格式写入 | `final-fmt.log`；首次差异保留 `format-check-initial.log` |

独立只读规格/质量评审未发现阻塞缺陷；已核原始 `n1-green` 日志与实际双连接轨迹。其非阻塞发现为本模块一条错误传播注释过强，已收窄：复用的 scalar preflight 会将部分 key 查询失败折为 `LOCAL_SOURCE_UNAVAILABLE`；成功准入另外核对可报错的销毁记录、CK 解包和包装行，不宣称所有拒绝保留原始 Backend 分类，不修改生产 helper。最终 Clippy/77 项回归/格式检查在该修订后执行。

**本片结论：** 已验证上述有限存储原型与指定反例，未提供生产恢复能力。没有新增依赖、schema、产品权限、IPC、持久协议或门禁，未提交。N2 的 Session 一次确认、取消、物理槽、旧结果失效，N3 的公开 IPC/UI，以及未知真实损坏准入、任意历史 ABA、进程崩溃、该原型的 WAL 物理清理、整库/跨机恢复均不在本片证明范围；既有遗忘回归通过不扩大这些承诺。根 crate 验证不代表桌面 workspace 或完整 G-L/G-W/G-M 通过。

## 11. N2 测试专用 Session 生命周期（2026-10-20）

作者在接续代码任务时明确选择“推进 N2 测试专用验证”（D106）。起点仍为 `codex/soul-rebuild-20261019` @ `6a56d852d23a051c7c4e9845642791295c541105 + dirty`；本节承接第 6.9 节的请求生命周期，不改变第 10 节原 N1 的历史验证范围。任务与单写者路径见[阶段计划第 13 节](2026-10-20-next-stage-plan.md#13-d106-测试专用-n2-session-生命周期)。

本片使用真实 Session、临时 SQLCipher 和合成凭据。Session 中持有字段与准备/确认/取消方法只在 `cfg(test)` 下存在；存储 `test-repair` feature 默认关闭，仅开发依赖启用以复用同一 N1 采集/事务代码。先验不新增明文或裸 CK 副本、不序列化、不进入审计。一个请求只对应一个目标，确认回显身份，匹配后消费；目标受管编辑和遗忘定向失效，无关写入由存储依赖复验允许。

恢复沿 Session → store guard → 事务同步完成，不增加修复异步任务。取消在确认前则拒绝旧请求，提交后取消不撤销已提交写入；已有起草 worker 仍服从真实物理槽和旧代次拒收。普通产品构建不开放恢复 API/IPC/UI；未知真实损坏准入、N3、生产恢复、任意历史 ABA、进程崩溃窗口和 WAL 物理清理均不由本片签发。

### 首次行为红测

主线程运行 `cargo test -p soulcore --lib n2_restores_summary_through_real_session_and_read --locked --offline`：编译成功（21.26 秒），测试 **0 passed / 1 failed**（0.34 秒），Cargo 退出 **101**。临时 Session 的合成 Memory 已正常写入、读取，随后在 `prepare normal snapshot` 处收到尚未实现的 N2 固定拒绝。此结果证明新增原型尚缺实现，不是已复现的生产恢复缺陷。

原始记录在仓库外 `E:\Project\Soul-checks-20261021-n2-session\n2-red.log` / `n2-red-result.json`；目录日期使用 UTC，本地执行日期为 2026-10-20（UTC−07:00）。同目录 `env.ps1` / `environment.json` 记录 Rust/Cargo 1.83、pwsh 7.6.5、既有 VS2022 MSVC/静态 OpenSSL、jobs=4、DEV/TEST DEBUG=0、incremental=0，沿用 target 路径，未安装依赖或修改全局配置。

### 实际实现与组合结果

`session_repair.rs` 及其 `tests.rs` 已实现私有原型和 12 项测试，`session.rs` 仅添加测试构建中的字段、初始化、模块和目标编辑/遗忘失效调用。N1 的回填事务算法保持，采集扩为 `capture_checked`：在同一事务内完成先验采集和调用者提供的真实 `soul_memory::read` 校验，避免嵌套 `transact` 或两次独立读取。原 N1 `capture` 继续作为本模块测试包装；公开测试类型的 Debug 只返回固定 redacted 标识，内部字段不打印，不可 Clone/Serialize。

实跑正例确认：正常读取 → 保有先验 → 仅破坏 summary ciphertext → 精确确认 → 更新 1 行 → 真实 Session 读取恢复；与损坏前完整持久表逐项相同，领域字段、密钥行、原 nonce、其他数据和审计均保持。重复确认拒绝。取消先发生时不写，提交后取消不撤销；替换、失败准备和重新选择同目标均不会恢复旧身份。

受管编辑覆盖空修改、同类型、同摘要、改后返回原值及失败修改；旧请求全部拒绝。正常遗忘销毁目标 CK/blob，旧确认不能恢复它，独立记忆仍可读。新增/编辑另一 Memory、设置 profile 语气及这些操作的审计写入后，目标恢复仍成立且独立修改保持。两个关联集合分别在采集前及准备后加入，普通 read 可成功，但 N2 拒绝并保持真实持久状态。事务 UPDATE 触发失败后无残留，即使解除故障也不能重放已消费确认。关闭额外连接并 drop Session 后，重新 open 成功，但旧请求与已损坏内容均不可用于重新准备。

成功与事务失败都使旧 held context、端点批准失效；批准重放时 loopback 请求数为 0。已有 owned draft worker 未结束时，N2 确认拒绝且消费，原 worker 身份和忙槽保留；worker 实际执行后，迟到结果拒收，不写 `draft.create`，已发的 1 次请求仍按真实 `egress.request` 审计保留。本片没有新异步恢复任务，不把这一观察表述为新恢复 worker 的取消/崩溃证明。

### 最终开发验证

下列命令由主线程在当前候选串行执行，日志及同名前缀 `-result.json` 均在上述仓库外目录。重复运行不累计测试数；最终核心与存储两组共 **150 项通过**，其中已包含 12 项 N2 和 11 项 N1。

| 实际命令 | 结果 | 日志 |
| --- | --- | --- |
| `cargo test -p soulcore --lib n2_ --locked --offline` | 12 passed / 0 failed，exit 0；编译 33.07 秒，执行 0.67 秒 | `n2-green.log` |
| `cargo test -p soulcore --lib --test session_memory_context --test profile_memory_commands --test session_e1 --test q2_recovery --locked --offline` | 36 + 4 + 3 + 27 + 3 = **73 passed**，exit 0；含 12 项 N2 | `core-regression.log` |
| `cargo test -p soul-store --lib --test conformance_real --test forget --test forget_scope --test malformed_nonce --test no_plaintext_at_rest --locked --offline` | 60 + 4 + 7 + 2 + 2 + 2 = **77 passed**，exit 0；含 11 项 N1 | `store-regression.log` |
| `cargo clippy -p soulcore -p soul-store --lib --tests --locked --offline -- -D warnings` | exit 0 | `clippy.log` |
| `cargo check -p soulcore --lib --locked --offline --message-format=json` | exit 0；实际 compiler-artifact 显示 soul-store/soulcore 均 `features=[]`、`profile.test=false` | `product-check.log` / `product-features.json` |
| `cargo fmt --all -- --check` | 最终在新进程运行，exit 0 | `fmt.log` |

普通依赖树也分别实跑：`cargo tree -p soulcore -e normal,build,features -i soul-store --locked --offline`，以及 `cargo tree --manifest-path apps/desktop/src-tauri/Cargo.toml -e normal,build,features -i soul-store --locked --offline`，均 exit 0，仅有 store default，无 `test-repair`。记录为 `root-feature-tree.log` / `desktop-feature-tree.log` / `feature-tree-result.json`。依赖树不替代桌面构建或平台测试；本轮只实际编译检查了普通核心库。

首次格式检查 exit 1，仅为本轮两个新增 Session 文件及存储模块 imports 排版；使用 `apply_patch` 修正，保留 `initial-fmt.log` / `initial-fmt-result.json`。同一 PowerShell 连续初始化 VS 环境时，在最后格式检查前出现 `The input line is too long` / `The syntax of the command is incorrect`；虽该次 Cargo fmt exit 0，仍保留 `sequence-environment-note.json` / `sequence-fmt-result.json`，并在新进程重跑最终格式检查，无该诊断且 exit 0。没有把工具环境提示隐去或当作业务断言失败。

不运行完整根/独立桌面测试、G-L/G-W/G-M、UI、安装、真实端点或真人效用；不续签历史平台结果，不开放生产恢复。两个锁文件和根 Cargo.toml 保持不变，所有此前 dirty 内容保留，未提交、推送或合并。

独立只读评审 `/root/n2_review` 已先核任务与本轮实际增量，再核原始红绿、回归、编译 feature 与格式记录，未发现代码阻塞。唯一非阻塞项是本节曾把同事务内 read 与先验采集的顺序写反；现已校准为“在同一事务内完成先验采集和真实 read 校验”，代码未变。评审只读原始执行证据，不冒称评审者重新运行测试。五份相关文档的本地链接目标、增量空白和新增文件尾随空白检查通过；这些文档检查不代替上述执行。

本片为 **REVIEWED，开发范围验证完成**；源码保持 dirty，未标正式 GATED/INTEGRATED。下一动作是在具体恢复需求与生产准入条件齐备时评估公开接线；N3、真实损坏准入与正式 DATA/MODEL 前置保持，不再重复本片相同覆盖面的合成验证。当前摘要仅维护在 [STATUS](../../../STATUS.md)。
