# Soul v0.5 详细框架图

依据：[v0.5 最终详细设计](2026-11-04-perception-modeling-v0.5.md)。状态：仅将已完成设计可视化，不新增能力或开工授权；现有质量与待验证项以原文为准。

[打开交互图：切换视图、缩放、查看节点说明](2026-11-05-perception-modeling-v0.5-framework.html)。交互图离线可用，不加载远程脚本或字体。

先看大白话版更容易入门：[v0.5 框架图（大白话版）](2026-11-05-perception-modeling-v0.5-plain-framework.html)，按用途、三本账、主流程、安全规则、研究支线和当前进度分开讲，代号集中在术语表。

图例区分现有能力、已有基础但待验证／扩展、设计规则、候选未实施、授权／数据边界、后置或冻结。配色随主题变化，以图例文字和节点详情为准；候选与后置采用虚框。实线表示关系，不代表该全链已交付；虚线表示条件、反馈或后续关系。

五张图的布局与 Mermaid 源码来自同一份 diagram-data.json。SVG 使用固定布局便于阅读；Mermaid 是可编辑的关系源，自动布局可能不同。未使用 Mermaid CLI 渲染 SVG。

## 01 · 总体框架

围绕完整使用结果组织职责；图中逻辑层不等于新建服务、crate 或数据库表。

![01 · 总体框架](assets/soul-v0.5-framework/overview.svg)

[SVG 矢量图](assets/soul-v0.5-framework/overview.svg) · [Mermaid 源文件](assets/soul-v0.5-framework/overview.mmd)

```mermaid
flowchart TB
  subgraph overview_g0["人的需要 → 完整使用结果"]
    direction LR
    u1["U1 按当前意图表达<br/>找回材料 → 形成可编辑草稿"]:::candidate
    u2["U2 回忆与反思<br/>有出处的回顾、解释与修订"]:::candidate
    u3["U3 事项回顾<br/>区分提案、承诺、完成证据"]:::candidate
    u4["行为研究<br/>限定渠道、时期、对象与 H"]:::candidate
  end
  subgraph overview_g1["三类输入分别保存、分别使用"]
    direction LR
    owner["本人视角<br/>我的解释、已确认偏好、纠正锁"]:::design
    evidence["证据视图<br/>支持 · 反证 · 来源 · 缺口 · 未知"]:::design
    goal["当前目标<br/>本次意图、范围、例外与约束"]:::known
  end
  subgraph overview_g2["既有运行骨架与按需扩展"]
    direction LR
    source["① 授权接入与规范化<br/>来源 / 会话 / 窗口 / 分区<br/>媒体、空正文、未知状态不等于不存在"]:::known
    store["② 本地加密证据<br/>SoulEvent / 来源 / 同意 / CK<br/>发生时间 ≠ 获取时间 ≠ 所述时间"]:::known
    model["③ 分析、确认与个人模型<br/>已有 Memory / 档案 / 图谱纠正<br/>候选语义能力按具体场景进入"]:::mixed
    retrieve["④ 检索与选材<br/>BM25 / 来源浏览 / 手选 Memory<br/>校验时间、归属、冲突与用途"]:::known
    control["⑤ 当前任务控制<br/>组合目标 + 本人视角 + 证据<br/>预览 / 批准 / 取消 / 结果结算"]:::mixed
    assist["⑥ 表达与辅助结果<br/>草稿 · 回忆答复 · 事项提案<br/>结果仍可纠正，不自动变成事实"]:::mixed
    semantic["候选语义对象<br/>言语行为 / 断言 / 记忆<br/>承诺 / 印象 / 偏好 / 目标 / 预测<br/>按消费者进入，不预建完整平台"]:::candidate
    feedback["⑦ 反馈、纠正与失效<br/>明确确认 → 更新受影响对象<br/>索引 / 缓存 / 准备 / 后台提交<br/>本人锁定不被新证据自动覆盖"]:::mixed
    measure["分层测量<br/>提取检索 / 应用 / 更新<br/>本人价值与负担 / 研究预测<br/>真实质量与合成接线分别验收"]:::design
  end
  subgraph overview_g3["贯穿边界：从入口到后台提交都要检查"]
    direction LR
    policy["核心政策与出网<br/>指定 origin + 生产 redactor<br/>单次批准 / 拒绝路径 / 第三人默认本地"]:::boundary
    forget["遗忘与独立副本<br/>主库 CK + 派生失效<br/>JSONL / 回放 / 旁路需分别处置"]:::boundary
    scope["状态与授权边界<br/>现行队列继续；新切片暂缓<br/>A2 / A3 / A4 / A15 / A16 按项决定"]:::boundary
  end
  subgraph overview_g4["研究支线与技术依赖"]
    direction LR
    c123["C1 / C2 → C3 → C5<br/>覆盖、关系 → 事件 → 未来预测"]:::candidate
    c4["C4 · EXP-010 诊断<br/>原回放 / 导出 → 严格引用核对"]:::mixed
    later["后置能力<br/>完整语义层 / 微调 / 多端 / MCP"]:::deferred
  end
  source --> store
  store --> model
  model --> retrieve
  retrieve --> control
  control --> assist
  assist -- "明确反馈" --> feedback
  feedback -. "失效 / 重算" .-> control
  model -. "按需展开" .-> semantic
  assist -- "结果证据" --> measure
  goal -. "三类输入共同进入任务" .-> control
  owner -.-> control
  evidence -.-> control
  classDef known fill:#effaf4,stroke:#218567,color:#173c2a
  classDef mixed fill:#eef6fd,stroke:#287bb5,color:#183b56
  classDef design fill:#f4f1fd,stroke:#6c5ec7,color:#35295d
  classDef candidate fill:#fffaec,stroke:#a37317,color:#5a421b,stroke-dasharray:5 4
  classDef boundary fill:#fff2f3,stroke:#b94b57,color:#612936
  classDef deferred fill:#f3f4f6,stroke:#667085,color:#344054,stroke-dasharray:5 4
```

| 模块 | 状态 | 职责、限制与依据 |
| --- | --- | --- |
| U1 按当前意图表达 | 候选，暂不实施 | 复用 ReplyIntent、手选 Memory、全局 voice；真实效果与 D109 扩展另验，不自动发送。（§1.1 / §7.2） |
| U2 回忆与反思 | 候选，暂不实施 | 已有来源浏览、BM25、研究 OwnerChat；正式入口与来源支持、纠正衔接仍缺。独立立项提议 A16 未批准。（§1.1 / §7.2 / A16） |
| U3 事项回顾 | 候选，暂不实施 | 人工 Assistance 已有；自动承诺抽取和真实完成核验未交付，不以后台任务成功代表完成。（§2.1 / §5.4 / §7.2） |
| 行为研究 | 候选，暂不实施 | 先检查数据可用性和事件定义，再检验未来预测；未回应不是建议忽略的价值标签。（§6） |
| 本人视角 | 设计规则／逻辑职责 | 本人对外部事实的声明保留归属；本人锁定只能由本人修改、解锁或遗忘。（§3.2） |
| 证据视图 | 设计规则／逻辑职责 | 观察与解释分开；来源可解引用不等于结论受支持。未知不能填成否定。（§3 / §4） |
| 当前目标 | 现有能力 | ReplyIntent 已有 Accept/Decline/Defer/AnswerOnly/Custom；当前目标不产生新来源或外发授权。（§2.1 / §3.2） |
| ① 授权接入与规范化 | 现有能力 | 使用获准的本机只读路径和现有导入；保留事件身份、来源、主体与正文引用。（§2 / §4.1–4.3） |
| ② 本地加密证据 | 现有能力 | 沿用 events 与既有密封身份，不新增同义 Observation 核心；可靠提交可见时间并非普遍已具备。（§2.2 / §4.1） |
| ③ 分析、确认与个人模型 | 已有基础 + 待验证／扩展 | 本人确认、机器解释与统计预测区分；完整语义层和自动抽取尚未实施。（§3.1 / §5） |
| ④ 检索与选材 | 现有能力 | 先复用既有能力。只有实际漏召回证据支持，才扩展查询改写、向量检索或图谱。（§4.6） |
| ⑤ 当前任务控制 | 已有基础 + 待验证／扩展 | 核心 runtime 负责共享边界；未来任务入口也不能自行决定授权或绕过遗忘。（§3.1 / §8） |
| ⑥ 表达与辅助结果 | 已有基础 + 待验证／扩展 | 只起草不发送。研究 OwnerChat 不等于已交付桌面问答；人工事项不等于自动承诺核验。（§2.1 / §7.2） |
| 候选语义对象 | 候选，暂不实施 | 保存来源、时间、范围、状态及替代关系；事实、声明、解释、预测各有不同权威。（§5.1–5.6） |
| ⑦ 反馈、纠正与失效 | 已有基础 + 待验证／扩展 | 按纠正类型、作用范围和来源变化失效或重算；不从改稿推断偏好，不持久化草稿编辑正文。（§3.2 / §5.3 / §5.5） |
| 分层测量 | 设计规则／逻辑职责 | 找到偏好、复述偏好、在新回答中遵循偏好是不同能力；反思价值不以人格复刻率替代。（§6.1 / §6.5） |
| 核心政策与出网 | 授权／数据边界 | 源文件、模型输出、配置和历史 prompt 不能授予权限；文档审查授权不扩展为聊天外发。（§8.1 / §8.4） |
| 遗忘与独立副本 | 授权／数据边界 | 独立副本无同一 CK 自动保护；墓碑摘要仍可链接且支撑再导入拒绝。A3/A7 决定进一步机制。（§8.2 / A3 / A7） |
| 状态与授权边界 | 授权／数据边界 | 最终设计不等于实施授权；不自动解冻 Memory、MCP 或新增研究。（§7 / §9） |
| C1 / C2 → C3 → C5 | 候选，暂不实施 | 元数据或等价获准来源足够后再构造事件；数据与口径未验证不能形成真实未回应标签。（§4 / §6 / §7.3） |
| C4 · EXP-010 诊断 | 已有基础 + 待验证／扩展 | 核心已有；真实链 M1-4 与计数 M1-7 按原范围继续；新增 C4 仍受 D129/A2/A3。（§7.3） |
| 后置能力 | 后置／保持冻结 | 只在具体使用方、收益、数据许可和遗忘机制满足时重新考虑，不是当前建设清单。（§7.5） |

## 02 · 三类输入与个人模型

个人模型是有范围、可修订的工作解释，不是单一永久人格真相。

![02 · 三类输入与个人模型](assets/soul-v0.5-framework/model.svg)

[SVG 矢量图](assets/soul-v0.5-framework/model.svg) · [Mermaid 源文件](assets/soul-v0.5-framework/model.mmd)

```mermaid
flowchart TB
  subgraph model_g0["来源与时间"]
    direction LR
    observation["原始观察<br/>谁 / 何时 / 对谁 / 说了什么<br/>引用、转述、玩笑、假设与否定<br/>历史命令不升级为当前指令"]:::known
    provenance["可解引用的来源链<br/>根源与转述链 / 当前有效性<br/>发生 / 获取 / 所述时间<br/>同源复述不算独立证据"]:::mixed
    statement["本人明确输入<br/>本人声明 / 确认 / 当前意图<br/>适用人物、场合与有效范围<br/>锁定与解锁由本人掌握"]:::mixed
  end
  subgraph model_g1["按需形成的语义职责"]
    direction LR
    claims["言语行为与断言<br/>他说已付款 ≠ 已经付款<br/>抽取忠实度 ≠ 命题真实性"]:::candidate
    commit["承诺与事项<br/>提案 → 接受 → 条件 → 履行<br/>声明完成 / 证据完成 / 认可完成"]:::candidate
    preference["记忆、偏好与目标<br/>本人确认 / 当次例外 / 历史倾向<br/>长期偏好不被当次任务隐式改写"]:::mixed
    impression["印象与候选解释<br/>持有者 / 对象 / 方面 / 范围<br/>支持 + 反证 + 未知 + 替代解释"]:::candidate
    prediction["限定条件的预测<br/>对象 / 情境 / 时限 / 结果定义<br/>预测时可得材料与实际结果"]:::candidate
    versions["派生对象共同信息<br/>来源 / 处理版本 / 产生与有效时间<br/>范围 / 状态 / 替代关系"]:::design
  end
  subgraph model_g2["进入当前任务时的三类输入"]
    direction LR
    view["本人视角<br/>采用有归属的本人声明与设定<br/>锁定值不被机器自动翻转"]:::design
    ev["证据视图<br/>支持 / 反驳 / 不足 / 来源有效性<br/>引用 ID 合法 ≠ 语义支持成立"]:::design
    now["当前目标<br/>本次接受 / 拒绝 / 延后 / 仅回答<br/>当前意图优先于历史习惯"]:::known
  end
  resolve["按类型处理冲突<br/>当次例外不改写长期偏好<br/>新证据仅重开未锁定机器解释<br/>问本人 / 查证 / 等待 / 保留未知"]:::design
  bundle["可检查的任务材料<br/>明确意图 + 有范围的个人信息<br/>来源与冲突说明 + 核心政策<br/>用于起草、回忆或事项回顾"]:::design
  observation --> claims
  provenance --> commit
  statement --> preference
  claims --> impression
  commit --> prediction
  preference --> versions
  impression -. "仅本人明确确认后" .-> view
  view --> resolve
  ev --> resolve
  now --> resolve
  resolve --> bundle
  statement -- "本人声明／明确确认" --> view
  provenance -- "有效来源支撑" --> ev
  statement -- "本次明确意图／指令" --> now
  classDef known fill:#effaf4,stroke:#218567,color:#173c2a
  classDef mixed fill:#eef6fd,stroke:#287bb5,color:#183b56
  classDef design fill:#f4f1fd,stroke:#6c5ec7,color:#35295d
  classDef candidate fill:#fffaec,stroke:#a37317,color:#5a421b,stroke-dasharray:5 4
  classDef boundary fill:#fff2f3,stroke:#b94b57,color:#612936
  classDef deferred fill:#f3f4f6,stroke:#667085,color:#344054,stroke-dasharray:5 4
```

| 模块 | 状态 | 职责、限制与依据 |
| --- | --- | --- |
| 原始观察 | 现有能力 | 沿 SoulEvent 与密封正文引用保留原观察；新纠正不改写原事件。（§4.1 / §5.2） |
| 可解引用的来源链 | 已有基础 + 待验证／扩展 | 解引用核查来源、主体、CK 与用途；提交可见时间缺失必须说明历史重建假设。（§4.1 / §4.2 / §5.3） |
| 本人明确输入 | 已有基础 + 待验证／扩展 | 偏好更改影响后续任务，历史仍解释过去；D109 范围持续至更改或遗忘。（§3.2–3.4） |
| 言语行为与断言 | 候选，暂不实施 | 分别检查抽取是否忠实、说话者有何依据、证据支持程度，不能压成单一概率。（§5.2–5.3） |
| 承诺与事项 | 候选，暂不实施 | 改期先记提案，时间经过不证明违约；条件、时区和来源覆盖须明确。人工 Assistance 已有。（§5.4） |
| 记忆、偏好与目标 | 已有基础 + 待验证／扩展 | 已有 Memory 与目标对象可复用；不得从编辑文字推断偏好或持久化草稿编辑正文。（§5.2 / §5.5） |
| 印象与候选解释 | 候选，暂不实施 | 不把模型解释归为本人内心；本人拒绝解释不生成‘讨厌被纠正’等新标签。（§5.2 / §5.5–5.6） |
| 限定条件的预测 | 候选，暂不实施 | 可测试既有关系未来表现，但不能凭单行关系数据分解人格成因。（§6.2 / §6.4） |
| 派生对象共同信息 | 设计规则／逻辑职责 | 解释版本化；确认不删除原反证；遗忘覆盖已忘正文，不能用保留历史为由存留。（§5.3） |
| 本人视角 | 设计规则／逻辑职责 | 本人视角不是外部事实认证；反证仍在证据视图单列。（§3.2） |
| 证据视图 | 设计规则／逻辑职责 | 两层核验：ID 属于有效材料；材料确实支持断言。（§4.6） |
| 当前目标 | 现有能力 | 在核心政策内运作；两条同范围明确偏好冲突只在影响当前结果时询问。（§3.2） |
| 按类型处理冲突 | 设计规则／逻辑职责 | 问题需能改变当前结果、避免重要错误或支持本人探索；不重复询问，不预建精确心理效用模型。（§3.2–3.4） |
| 可检查的任务材料 | 设计规则／逻辑职责 | 材料有限且用途相关；模型输出不自授事实地位或执行权限。（§3.1 / §4.6） |

## 03 · 一次起草／问答任务

把检索正确、实际应用、授权与最终使用结果分开核验。

![03 · 一次起草／问答任务](assets/soul-v0.5-framework/task.svg)

[SVG 矢量图](assets/soul-v0.5-framework/task.svg) · [Mermaid 源文件](assets/soul-v0.5-framework/task.mmd)

```mermaid
flowchart TB
  subgraph task_g0["执行分路：本地与 E1 共用核心边界"]
    direction LR
    local["本地确定性模板<br/>D109 typed 人物／场合语域<br/>精确范围 / 显式确认<br/>持续到更改或遗忘"]:::known
    approval["E1 外发前核验<br/>指定 origin / 生产 redactor<br/>预览 / 单次批准 / 拒绝路径<br/>第三人数据默认留在本机"]:::boundary
    endpoint["获准模型端点<br/>仅发送本次批准材料<br/>接收方、预算、用途按任务限定"]:::known
    d109["D109 说明 Memory 的歧义<br/>普通手选 → E1 材料路径存在<br/>产品表述与 UUID 脱敏待澄清"]:::boundary
    stop["拒绝／失效／取消<br/>不出网或终止本次操作<br/>保留停止原因，不填成功"]:::boundary
    output["模型结果<br/>引用、意图与边界再核查<br/>结果不是新授权或永久事实"]:::design
  end
  request["本人发起当前任务<br/>目标、人物／场合、意图和范围<br/>桌面 / 本地 API / 脚本共享核心"]:::known
  selection["检索与材料选择<br/>来源浏览 / BM25 / 手选 Memory<br/>时间、身份、冲突、许可核对"]:::known
  intent["当前意图与确认偏好<br/>ReplyIntent / 全局 voice / 档案<br/>明确目标优先于历史倾向"]:::mixed
  sourcecheck["两层引用核验<br/>ID 属于本次有效材料<br/>材料是否真正支持该断言"]:::design
  prepare["准备任务材料<br/>目标 + 本人视角 + 证据<br/>主体 / 用途 / 来源 / 版本有效性"]:::mixed
  draft["交付可检查的结果<br/>草稿 / 回忆答复 / 事项提案<br/>本人查看、编辑或放弃"]:::mixed
  feedback["明确反馈与纠正<br/>确认 / 修订 / 拒绝 / 遗忘<br/>使同范围后续任务实际改变<br/>不从改稿自动抽取偏好"]:::mixed
  evaluation["按结果测量<br/>检索是否正确 → 是否实际会用<br/>事实与承诺 / 当前意图 / 表达<br/>本人负担与反思价值"]:::design
  future["草稿与真实历史关联<br/>仅为后续候选 A8<br/>相似不证明作者或采用<br/>留存、期限与遗忘另定"]:::deferred
  request --> selection
  selection --> prepare
  intent --> prepare
  sourcecheck --> prepare
  prepare -- "本地" --> local
  prepare -- "E1" --> approval
  approval -- "批准有效" --> endpoint
  approval -- "拒绝 / 失效" --> stop
  endpoint --> output
  d109 -. "仅普通手选；需澄清" .-> approval
  local --> draft
  output --> draft
  draft --> feedback
  draft --> evaluation
  draft -. "另行批准后" .-> future
  classDef known fill:#effaf4,stroke:#218567,color:#173c2a
  classDef mixed fill:#eef6fd,stroke:#287bb5,color:#183b56
  classDef design fill:#f4f1fd,stroke:#6c5ec7,color:#35295d
  classDef candidate fill:#fffaec,stroke:#a37317,color:#5a421b,stroke-dasharray:5 4
  classDef boundary fill:#fff2f3,stroke:#b94b57,color:#612936
  classDef deferred fill:#f3f4f6,stroke:#667085,color:#344054,stroke-dasharray:5 4
```

| 模块 | 状态 | 职责、限制与依据 |
| --- | --- | --- |
| 本人发起当前任务 | 现有能力 | 未来多端也沿共享 runtime；研究 OwnerChat 与正式桌面问答状态须区分。（§2.1 / §3.1） |
| 检索与材料选择 | 现有能力 | 当前任务决定需要什么；不预建统一图谱。不得将失效来源或已遗忘对象送入准备材料。（§4.6） |
| 当前意图与确认偏好 | 已有基础 + 待验证／扩展 | D109 typed 人物／场合规则不自动进入 E1；偏好应用与材料检索是不同能力。（§2.1 / §3.2 / §5.5） |
| 两层引用核验 | 设计规则／逻辑职责 | ID 核验可确定性完成；语义支持需任务标注或人工核对。OwnerChat 的 ID 检查不证明来源支持。（§4.6 / §6.1） |
| 准备任务材料 | 已有基础 + 待验证／扩展 | 准备后到批准、提交之间也可能发生纠正或遗忘，应使受影响准备失效。（§5.3 / §5.6 / §8.3） |
| 本地确定性模板 | 现有能力 | 自动应用范围仅本地模板。不从改稿推断偏好；普通记忆编辑会停用该偏好并需重新确认。（§2.1 / §5.5 / D109） |
| E1 外发前核验 | 授权／数据边界 | 无授权、拒绝、401 或规定停止条件触发时停止；不能换通道或凭据绕过。（§8.1 / §8.4） |
| 获准模型端点 | 现有能力 | 现有出网能力不证明真实质量；中转和实际提供方保留政策须分别核对。（§8.4） |
| D109 说明 Memory 的歧义 | 授权／数据边界 | 不是 typed 偏好自动应用。说明文本可被选中但仍经脱敏、预览和批准；A15 尚未批准扩展。（§2.1 / A15） |
| 拒绝／失效／取消 | 授权／数据边界 | 授权或准备失效应回到核心拒绝与重新准备路径；本图不扩大重试权限。（§3.1 / §8） |
| 模型结果 | 设计规则／逻辑职责 | 外发成功只证明调用层成功；真实质量、本人收益仍须测量。（§6.1 / §6.5） |
| 交付可检查的结果 | 已有基础 + 待验证／扩展 | Soul 知道生成或复制，不天然知道最终发出的文字；当前不保存草稿编辑正文。（§6.5 / A8） |
| 明确反馈与纠正 | 已有基础 + 待验证／扩展 | 反馈改变相关对象与准备；本人只拒绝某解释时，不生成额外人格标签。（§5.3 / §5.5） |
| 按结果测量 | 设计规则／逻辑职责 | 测试纠正后下一次输出，防止只保存未应用；合成接线与真实效果分别记。（§6.1 / §6.5） |
| 草稿与真实历史关联 | 后置／保持冻结 | 不得把可能被 AI 影响的后续文字当成纯本人历史；当前授权不形成新的草稿留存。（§6.5 / A8） |

## 04 · 回复研究与 C1–C5

主队列规则不随结果变化；C4 的现有诊断路径独立于新旁路和事件表。

![04 · 回复研究与 C1–C5](assets/soul-v0.5-framework/research.svg)

[SVG 矢量图](assets/soul-v0.5-framework/research.svg) · [Mermaid 源文件](assets/soul-v0.5-framework/research.mmd)

```mermaid
flowchart TB
  subgraph research_g0["若选用 W：竞争风险，不是把 W 当普通删失"]
    direction LR
    hazards["联合风险<br/>pR(j) + pW(j) ≤ 1<br/>每段互斥；仍活动才进入风险集"]:::candidate
    survival["活动概率<br/>S(j) = S(j−1) × [1−pR(j)−pW(j)]"]:::candidate
    cif["回应累积发生概率<br/>FR(t) = Σ S(j−1) × pR(j)<br/>有 W 时不能套 1−KM"]:::candidate
  end
  licensed["明确来源与研究口径<br/>渠道 / 对象 / 窗口 / 分区 / H<br/>A2 开工；A3 字段；A4 口径；A5 来源"]:::boundary
  existing["现有原回放与导出<br/>指定原窗口与原分区<br/>缺来源关联时停止"]:::known
  c12["C1 + C2 或等价获准元数据<br/>全部结构行与覆盖依据<br/>作者、时间、顺序、引用、@ 集合<br/>无字段 ≠ 未解析；W 可观测待验证"]:::candidate
  wtest["W 的前置条件<br/>原触发身份 + 真实撤回时间 + 顺序<br/>A4 选定全部有效触发撤回为终止<br/>不通过：相关灰提示为未知"]:::boundary
  c4["C4 · EXP-010 严格引用诊断<br/>核心已有；不依赖 C1–C3<br/>M1-4 真实链 / M1-7 真实计数<br/>新增 C4 仍受 D129、A2/A3"]:::mixed
  event["C3 · 可识别候选事件<br/>t0 为首次合格触发，追加不重置<br/>私聊：下一本人发言<br/>群聊：事件内引用 / 显式 @"]:::candidate
  state["状态机：何时关闭<br/>最早 R / 合格 W / H / 覆盖结束<br/>下一合格触发可重开；t0 不移动<br/>缺口与窗口边界不得猜新起点"]:::design
  hidden["可能隐藏的开启<br/>未解析他人 @ / 引用<br/>历史撤回抹去原触发<br/>单列数量与范围，不虚构分母"]:::boundary
  quality["独立检查主队列资格<br/>t0 已知；完整 [t0, t0 + H] 覆盖<br/>相关作者 / 引用 / @ / 顺序可靠<br/>即使早有 R 或 W 也检查至 H"]:::boundary
  main["主分析队列<br/>同一事件集：主二项 + 主时间<br/>已知 R 且在 H 内、W 前 = 1<br/>先 W 或可靠全程无 R = 0"]:::design
  outside["主队列外：敏感性集合<br/>已知阳性 / 已知阴性 / 未知<br/>后来出现 R 也不重返主队列<br/>首次时间可已知或只知区间"]:::design
  bounds["全候选集合的回应率界限<br/>阳性数 = 主队列阳性<br/>＋ 队列外已知阳性<br/>下界：阳性 / 全候选<br/>上界：(阳性 + 未知) / 全候选"]:::design
  predict["C5 · 先可行性，再固定 H<br/>时间走前留出 / 简单对照<br/>Brier / 校准 / 区分能力 / 不确定性<br/>不可评比例与相关簇一并报告"]:::candidate
  time["首轮主时间分析<br/>沿同一可靠主队列，分析到 H<br/>经验 F̂_R(H) = 二项阳性比例<br/>模型预测偏差属于校准问题"]:::candidate
  extensions["后续扩展：另定队列和方法<br/>区间删失 / 随访缺口 / IPCW<br/>额外假设与支持范围须说明<br/>不同队列结果不能互相印证"]:::deferred
  licensed --> c12
  existing --> c4
  c12 --> event
  wtest --> state
  event -. "定义状态" .-> state
  event --> quality
  state -. "状态不缩短质量检查" .-> quality
  quality -- "全部合格" --> main
  quality -- "任一不可靠" --> outside
  outside -- "合并已知计数" --> bounds
  main -. "计入主队列阳性" .-> bounds
  main --> predict
  main -. "同一队列" .-> time
  outside -. "未来另行设计" .-> extensions
  hazards --> survival
  survival --> cif
  classDef known fill:#effaf4,stroke:#218567,color:#173c2a
  classDef mixed fill:#eef6fd,stroke:#287bb5,color:#183b56
  classDef design fill:#f4f1fd,stroke:#6c5ec7,color:#35295d
  classDef candidate fill:#fffaec,stroke:#a37317,color:#5a421b,stroke-dasharray:5 4
  classDef boundary fill:#fff2f3,stroke:#b94b57,color:#612936
  classDef deferred fill:#f3f4f6,stroke:#667085,color:#344054,stroke-dasharray:5 4
```

| 模块 | 状态 | 职责、限制与依据 |
| --- | --- | --- |
| 明确来源与研究口径 | 授权／数据边界 | 群聊许可不扩展至私聊或 Telegram；先确认研究与数据授权，不创建未立项的 EXP-012。（§7.3 / A2–A5） |
| 现有原回放与导出 | 现有能力 | EXP-010 2a/2b 沿原有范围；缺原分区不能扩大读取补猜。（§2.3） |
| C1 + C2 或等价获准元数据 | 候选，暂不实施 | C1/C2 可同次旁路实现；随机运行 UUID 关联配对输出，不改冻结 JSONL。主库以外副本需 A3/A7 处置。（§4.3–4.4） |
| W 的前置条件 | 授权／数据边界 | 所有有效触发项可靠撤回且无未知，才可记 W；历史快照可能抹去开启身份。（§4.4–4.5 / A4） |
| C4 · EXP-010 严格引用诊断 | 已有基础 + 待验证／扩展 | 技术独立不等于开工豁免。旧队列按原范围继续，真实链与计数证据仍待取得。（§2.1 / §7.3） |
| C3 · 可识别候选事件 | 候选，暂不实施 | 每会话或每会话触发者一个活动事件；旧无关引用不算，at_only 单列；连续事件保留簇。（§4.5） |
| 状态机：何时关闭 | 设计规则／逻辑职责 | 事件状态关闭与研究资格是两条流；没有回应也可在 H 后新开，但不能作为独立信息倍增。（§4.5） |
| 可能隐藏的开启 | 授权／数据边界 | 不在可识别候选集合中的事件不能被上下界补齐，缺失不是未回应。（§4.4–4.5 / §6.2） |
| 独立检查主队列资格 | 授权／数据边界 | 未知出现在 R 之后也不缩短规则；相关字段失效的阳性、阴性一视同仁排除。（§4.5 / §6.2） |
| 主分析队列 | 设计规则／逻辑职责 | 只在同一测试事件集比较总体率、联系人历史率与候选模型；训练和切分不泄漏未来。（§6.2–6.3） |
| 主队列外：敏感性集合 | 设计规则／逻辑职责 | 该集合不参与主 Brier 或主校准；未知结局仅用于敏感性上下界。（§6.2） |
| 全候选集合的回应率界限 | 设计规则／逻辑职责 | 100 个候选：主队列30阳/20阴，队列外10阳/5阴/35未知 → 40%–75%；不覆盖未识别开启。（§6.2） |
| C5 · 先可行性，再固定 H | 候选，暂不实施 | 完整覆盖结果仅代表所选范围；不能声称所有渠道或生活覆盖完整。合成恢复不证明真实收益。（§6.2 / §7.3） |
| 首轮主时间分析 | 候选，暂不实施 | 共同队列无提前删失。若经验值不一致先查队列、标签和边界。（§6.3） |
| 后续扩展：另定队列和方法 | 后置／保持冻结 | 固定时限有价值且数据足够后才扩展；行政 Brier、竞争风险评分需满足各自条件。（§6.3） |
| 联合风险 | 候选，暂不实施 | 不能独立拟合两个无约束概率再相加。（§6.3） |
| 活动概率 | 候选，暂不实施 | W 是操作性事件终止，不表示以后这个人不能再发言。（§6.3） |
| 回应累积发生概率 | 候选，暂不实施 | 未验证可观测性或未选 W 时，不实例化此竞争终止模型。（§6.3） |

## 05 · 纠正、授权与遗忘

所有后台与前台路径沿共享核心边界；独立副本不能靠主库密钥销毁自动清除。

![05 · 纠正、授权与遗忘](assets/soul-v0.5-framework/lifecycle.svg)

[SVG 矢量图](assets/soul-v0.5-framework/lifecycle.svg) · [Mermaid 源文件](assets/soul-v0.5-framework/lifecycle.mmd)

```mermaid
flowchart TB
  subgraph lifecycle_g0["纠正：不改写原始证据，不自动翻转本人锁定"]
    direction LR
    change["本人明确纠正<br/>抽取 / 事实 / 偏好 / 目标 / 解释<br/>明确对象、范围和锁定状态<br/>修改 / 解锁 / 遗忘由本人发起"]:::mixed
    locked["本人锁定对象<br/>任务按范围采用本人设定<br/>新证据仅形成可见冲突<br/>不会自动重开或覆盖锁定"]:::boundary
    refresh["受影响的派生状态<br/>解释 / 索引 / 缓存 / 预测<br/>准备材料 / 批准有效性 / 后台提交<br/>失效或重算，防迟到写回"]:::design
  end
  subgraph lifecycle_g1["外发：每次任务的实际接收方与材料"]
    direction LR
    scope["授权范围<br/>来源 / 会话 / 类别 / 用途<br/>接收方 / 预算 / 有效期 / 停止条件"]:::boundary
    egress["核心外发路径<br/>指定 origin → redactor → 预览<br/>单次批准有效才发送材料<br/>第三人数据默认不出本机"]:::known
    recipient["接收方与回执<br/>中转与实际上游分别核对<br/>拒绝 / 401 / usage 未知按任务停止<br/>不写正文的审计"]:::boundary
  end
  subgraph lifecycle_g2["遗忘：主库、派生物、独立副本分别处置"]
    direction LR
    forget["本人请求遗忘<br/>当前单位：Memory / Contact / CK<br/>停止使用相关材料与旧副本<br/>单条消息独立密钥语义本期不新增"]:::known
    command["独立副本清除准备<br/>候选：CK 销毁前解析必要 UID<br/>一次性指令受保护、短期处理<br/>完成或整批删除后销毁指令"]:::candidate
    copies["独立文件／研究副本<br/>JSONL / 回放集 / EXP-010 输出<br/>旁路 / 事件表 / 后续派生文件<br/>不受主库 CK 自动控制"]:::boundary
    destroy["主库 CK 销毁与派生失效<br/>正文不可解密；索引缓存需同步处理<br/>准备与后台结果不得回写旧信息<br/>这不证明所有副本已删除"]:::mixed
    tombstone["仍保留的墓碑摘要<br/>value_hash 无密钥、可链接<br/>已知标识可比对；低熵可枚举<br/>用于拒绝遗忘身份再导入"]:::boundary
    fallback["清除失败／无法识别批次<br/>停止使用 → 按许可整批删除<br/>无法控制的另行副本写明未知<br/>不能用事后 hash 比对保证找全"]:::design
  end
  report["分别报告处置结果<br/>本地已删 / 待处置 / 仍保留<br/>提供方删除或到期状态<br/>不可验证、不可控制的副本"]:::design
  change --> locked
  locked --> refresh
  scope --> egress
  egress --> recipient
  forget -. "候选清除机制" .-> command
  command -. "受控处置" .-> copies
  forget -- "现有遗忘" --> destroy
  command -. "不得靠摘要保证清除" .-> tombstone
  copies --> fallback
  destroy --> report
  tombstone --> report
  fallback --> report
  classDef known fill:#effaf4,stroke:#218567,color:#173c2a
  classDef mixed fill:#eef6fd,stroke:#287bb5,color:#183b56
  classDef design fill:#f4f1fd,stroke:#6c5ec7,color:#35295d
  classDef candidate fill:#fffaec,stroke:#a37317,color:#5a421b,stroke-dasharray:5 4
  classDef boundary fill:#fff2f3,stroke:#b94b57,color:#612936
  classDef deferred fill:#f3f4f6,stroke:#667085,color:#344054,stroke-dasharray:5 4
```

| 模块 | 状态 | 职责、限制与依据 |
| --- | --- | --- |
| 本人明确纠正 | 已有基础 + 待验证／扩展 | 不同类别不共用无类型‘用户说了算’开关；外部事实反证不因本人设定而删除。（§3.2 / §5.3） |
| 本人锁定对象 | 授权／数据边界 | 明确声明保持本人视角归属，不自动变为已证实事实。（§3.2–3.4） |
| 受影响的派生状态 | 设计规则／逻辑职责 | 后台提交前核验输入版本、用途与遗忘状态；具体切片按需要实现，不预建通用任务平台。（§5.3 / §5.6 / §8.3） |
| 授权范围 | 授权／数据边界 | 历史 prompt、源文本、模型输出不能授予权限；审查文档不授权读取聊天。（§8.1 / §8.4） |
| 核心外发路径 | 现有能力 | 只起草不发送指消息发送；模型材料外发仍需既有批准。（§8.1） |
| 接收方与回执 | 授权／数据边界 | 上游不训练或留存政策不自动约束中转；缺证据写未知，不重试绕过。（§8.4 / A13） |
| 本人请求遗忘 | 现有能力 | 主库请求不能因等候副本清除而无限延迟；删除用户数据需相应授权。（§2.2 / §8.2 / A6） |
| 独立副本清除准备 | 候选，暂不实施 | A3/A7 决定内存或加密暂存、位置、权限及恢复；不得留下新的明文身份映射。（§8.2 / A3 / A7） |
| 独立文件／研究副本 | 授权／数据边界 | 可可靠定向清除则按授权执行；否则整份删除受影响批次，授权未明确先停用并报告。（§8.2） |
| 主库 CK 销毁与派生失效 | 已有基础 + 待验证／扩展 | 现有销毁与拒绝语义保留；扩展对象需接入来源失效，不以界面隐藏替代遗忘。（§8.2–8.3） |
| 仍保留的墓碑摘要 | 授权／数据边界 | 清除摘要会牵动再导入拒绝；A7 决定取舍，不能承诺‘不可反推／完全匿名’。（§8.2 / A7） |
| 清除失败／无法识别批次 | 设计规则／逻辑职责 | 没有删除授权先停用并报告待处置范围；CK 销毁后 identity_ref 不可解密。（§8.2） |
| 分别报告处置结果 | 设计规则／逻辑职责 | 本地墓碑摘要列为仍保留；不承诺 SSD 物理擦除、管理员取证防护或远端无法验证的删除。（§8.2–8.3） |

## 验证与维护

- 本次是文档可视化；未修改应用、读取真实来源或进行模型质量实验。图面依据已由独立只读 agent 核对关键依赖与边界。
- 主分析与敏感性集合、C4 独立路径、D109 typed/说明 Memory、墓碑摘要与副本清除均按最终 v0.5 表达。
- 无本地 Mermaid CLI；可编辑源使用基础 flowchart 语法。SVG 由随附生成器固定布局输出，XML 与尺寸检查、工具渲染预览分别验证，不把它说成 Mermaid 编译通过。
- 重生成：在本文件目录下执行 node assets/soul-v0.5-framework/render.mjs；文本均以 UTF-8 读写。不安装依赖、不出网。

源数据：[diagram-data.json](assets/soul-v0.5-framework/diagram-data.json)；生成器：[render.mjs](assets/soul-v0.5-framework/render.mjs)。
