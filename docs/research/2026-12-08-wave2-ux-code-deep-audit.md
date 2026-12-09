<!--
- Model: Carbon + Neon (Cross-Review)
-->

---

**1.** **核心起草流存在“窄窗吞输入框 + 切语气清屏 + 键盘断流”三大硬伤**：导航直进 `#/draft` 时粘贴框被塞入左栏（`Draft.tsx:457,491`），在 `≤1250px` 窗口下直接 `display: none` 隐身（`styles.css:1034-1037`）；点击快捷语气胶囊对本地主按钮无效，反而触发 `memoryEdit()` 清空已生成草稿与记忆上下文（`Draft.tsx:261-280,375-381`）；`Home.tsx:140-148` 与 `Draft.tsx:405-409` 缺失或排斥 `Cmd+Enter`。
**2.** **代码层检出 4 类阻断级 Bug、状态串扰与隐私驻留隐患**：`DraftConversation.tsx:264,381` 本地 UTF-32 字数校验差异会误将全局 `draftLane` 永久锁死为 `uncertain`（逼用户重启应用）；`draftPaste.ts:1-15` 在非粘贴分支或同路由下令私密原文常驻内存；`core.ts:1288-1292,1330-1441` 漏配 10+ 写命令 `correlationId` 且共享模块级单例，叠加 `window.focus` 对账导致自回声报错与切窗误清草稿；`App.tsx:75-77` 启动后永不刷新 `configSnapshot()`。
**3.** **视觉尚未达到 Tier B 工作台密度与无障碍红线**：`styles.css:19,24` 暗色 `--accent`（`#e5b368`）与 `--warn`（`#ebb363`）撞色致告警失明，亮色 `--accent`（`#b86b24`）在主按钮白字与激活胶囊上对比度仅 `4.06:1` / `3.57:1`（`styles.css:57-59,263-275,670`）；`Draft.tsx:111-125,490` 首屏低频面板叠床架屋；`WorkspaceLayout.tsx:19-23` 窄窗抽屉无遮罩导致点击穿透且 `Esc` 脱离 `<aside>` 即失灵。

## 1. “真的顺手好用吗？”（高频核心流 UX 尸检）

按「唤起 → 粘贴 → 脱敏确认 → 1 键生成/换语气 → 复制带走」逐帧追踪，主路径卡在 4 处断点：

- **唤起与粘贴双轨跳栏，分屏/高缩放下输入框直接消失**：`Home.tsx:140-148` 快速粘贴框无 `autoFocus` 与 `onKeyDown`，贴完按 `Cmd/Ctrl+Enter` 无响应，必须摸鼠标点「去起草」。从导航直进 `#/draft`（`paste === null`）时，`Draft.tsx:402,457,491` 将 `pastePanel` 塞进 `205px` 左栏且关闭 `autoFocus`；一旦窗口 `≤1250px`（笔记本半屏或 14 寸屏 125%/150% DPI 缩放），`.workspace-sources` 变 `display: none`（`styles.css:933,1023-1037`），主屏完全找不到原文输入框。
- **快捷语气胶囊“假 1 键换语气，真 1 键清屏”**：`QUICK_INTENTS` 紧贴主按钮「写一版草稿」上方，但本地 `write()` 调用 `draftReply(ticket.text)` 根本不传 `intent`（`Draft.tsx:261-280`，仅端点路径 `describe()` 读取 `290-308` 行）。更致命的是点选胶囊走 `editIntent() → memoryEdit()`（`Draft.tsx:365-381`），直接执行 `setOutcome({ kind: "none" })` 并清空已选 `memory`/`insight`/`assistance`——刚写出草稿想换语气，草稿与上下文瞬间归零。从概览贴入时，胶囊还与下方 `<ReplyIntentFields>`（`Draft.tsx:412-419,493`）同屏重复操纵同一状态。
- **跨平台键盘流与焦点闭环断裂**：`Draft.tsx:405-409` 硬编码 `event.ctrlKey && !event.metaKey`，macOS `Cmd+Enter` 失效且缺直达个人端点的 `Cmd/Ctrl+Shift+Enter`；弹出 `Confirm` 脱敏面板（`Draft.tsx:551-605`）后焦点未移至主按钮（`582` 行），缺 `Cmd/Ctrl+Enter` 批准与 `Esc` 撤回；`WorkspaceLayout.tsx:19,23` 将 `Escape` 绑在 `<aside>` 上，打开抽屉后焦点仍在触发按钮或主区，按 `Esc` 无法关闭。
- **复制抢焦与高频切窗误清草稿**：`Draft.tsx:402` 与 `Result`（`650` 行）双 `autoFocus` 抢焦，缺未选中态 `Cmd/Ctrl+Shift+C` 一键复制及 `663` 行复制态 2 秒自动复位。主人切去聊天软件核对再 `Cmd+Tab` 回焦时，`core.ts:1426` `window.focus` 触发 `reconcile()`，只要后台采集等令全局 `sequence` 递增，`Draft.tsx:175-180` 会连未依赖外部可变源的纯粘贴草稿一并清空。

## 2. 代码级真实 Bug、内存泄漏与隐私/安全隐患

1. **纯本地字数校验异常误触发全局端点永久熔断（P0 阻断 Bug）**
   - **位置**：`DraftConversation.tsx:258-265,376-385,564`（关联 `275,298-300,320-323`）。
   - **机制**：`381` 行用 `Array.from(row.body).length`（UTF-32 码点数）强校验后端 `value.total_chars`；遇 ZWJ 复合 Emoji 或前后端计数口径偏差时抛普通 `Error`，进入 `perform` 的 `catch`（`264` 行）触发 `draftLane.finish(slot, true)`，**将全局 `draftLane` 永久锁死为 `uncertain = true`**，弹出「请完全退出并重新打开应用」。一次只读片段预览校验直接废掉整次会话的模型通道。
2. **第三方私密粘贴原文跨分支常驻堆内存 + 同路由吞粘贴**
   - **位置**：`draftPaste.ts:1-15`、`Draft.tsx:110-125,131,167`。
   - **机制**：模块全局变量 `pendingPaste` 仅在 `OrdinaryDraft` 挂载后的 `useEffect`（`167` 行）清理。若 `#/draft` 命中 `resumeId`/`scoped`/`conversation` 分支（`110-125` 行）或在挂载前切走路由，`clearDraftPaste()` 永不执行，敏感原文常驻 JS 内存并在稍后切回粘贴模式时幽灵回填；若已在 `#/draft` 再次调用 `openDraftFromPaste`，因 `location.hash` 未变不触发重挂载，新粘贴直接被吞。
3. **写命令漏配 `correlationId` 回声自杀 + 运行时单例生命周期竞态**
   - **位置**：`core.ts:1018-1023,1066-1087,1288-1292,1316-1327,1330-1441,1508,1520,1743,1826`。
   - **机制**：① `runtimeCommands` 白名单仅列 11 个命令，漏掉 `create_memory`、`configure_user_endpoint`、`create_assistance_goal`/`edit_assistance_goal`/`act_assistance_item`、`ignore_local_insight`/`recompute_local_insight` 等写操作；后端广播 `soul-runtime-change` 时因 `correlation_id === null` 被 `own()`（`1345` 行）误判为外部并发写塞入 `externalOperations`，致紧随其后的读取抛 `DraftSourceChangedError`。② `startRuntimeEvents()` 共用模块级 `runtimeReconciliationPending`，StrictMode 双挂载或重连时旧实例 `stop()`（`1438-1440` 行）会误清活跃实例刚置位的对账锁，击穿 `hasPendingSourceChanges()` 并发保护。
4. **无依赖 `useEffect` 微任务空转风暴**
   - **位置**：`DraftConversation.tsx:461-466`。
   - **机制**：漏写依赖数组且 `462` 行未检查 `!hasPendingSourceChanges()`；输入 `intent.note` 每敲一字或处于外部变更待对账期，每次渲染都会排入微任务调用 `proceed()`，极易在 `metadataRefresh`/`listWanted` 切换间隙诱发竞态重读。
5. **顶层配置失步、外部快照撕裂与异常吞没**
   - **位置**：`App.tsx:75-77`、`Home.tsx:68,100-124`、`Draft.tsx:95,155`、`NavRail.tsx:15,22,44-45`。
   - **机制**：`App.tsx:75` 初始化后仅重读 `sessionStatus()` 漏掉 `configSnapshot()`，致授权目录或端点变更后传给 `Home`/`Settings` 的快照陈旧；`Home.tsx:106` 静默吞错导致采集状态异常时永卡「读取中…」且未订阅 `subscribeDraftSource`；`Draft.tsx:155` 在 render 期裸调 `draftMaterialSelection.generation()` 而非 `useSyncExternalStore`，并发渲染下 `displayCurrent` 判定可能撕裂；`NavRail.tsx:22` render 期同步 `setState` 在切路由时强行折叠「更多工具」，且亮/暗主题未落 `localStorage`。

## 3. 视觉与 `craft-ui` v4.1（Tier B 生产级工作台）审美找茬

- **暗色主色/告警撞色 + 亮色对比度未过 WCAG AA**：`styles.css:19,24` 暗色 `--accent: #e5b368` 与 `--warn: #ebb363` 色相/明度几乎重合，`p[role="status"]`/激活胶囊与 `p[role="alert"]`/`.refusal` 无法凭色彩快速区分风险等级。亮色 `--accent: #b86b24`（`styles.css:54-59,238,263-275,333,670`）配主按钮白字仅 **`4.06:1`**，选中胶囊 `button[aria-pressed="true"]` 与当前导航 `[aria-current="page"]` 跌至 **`3.57:1`**，`--bg` 链接仅 **`3.73:1`**（均低于正文 AA `4.5:1`）；`--line-strong` 在面板上仅 `1.42:1~1.61:1`，输入框轮廓发飘。
- **首屏“面板套面板”吞噬 40% 纵向工作区**：`Draft.tsx:111-125,490` 为单个「输入方式」下拉和单个「按联系人/场合」入口各套一整块带阴影 `.panel`（`padding: 20px 22px`），再叠 4 颗不可点击也不指示进度的 `.task-steps` 静态死胶囊；窄窗抽屉 `<aside>`（`styles.css:1039-1054`）自带边框圆角阴影，内部子组件再套 `.panel` 形成双层边框与双倍 `20px` 内边距。
- **窄窗点击穿透误触、双滚动条与动效硬切**：`WorkspaceLayout.tsx:22` 无背景遮罩，靠 `.workspace-main` 冒泡 `onClick` 关抽屉——点击主区收起抽屉时若落点在「确认，开始生成」上会**直接穿透触发提交**；`styles.css:621-632,951,1039-1054` 抽屉 `display: none/block` 与 `.nav-tools-toggle::after` 旋转均无 `transition` 硬切，侧栏硬编码 `max-height: calc(100vh - 150px)` 在顶部出现告警条时会撑出双滚动条。

## 4. Top 6 按 ROI 排序的最小外科优化清单

| 排序 | 精确位置 | 根因 | 最小外科改法（零新增用户步骤） | 验收方式 |
| - | - | - | - | - |
| **#1** | `Draft.tsx:111-125, 402, 457, 490-491` | `paste === null` 输入框进隐藏左栏；首屏单控件面板与静态步骤胶囊占屏 | `pastePanel` 固定在 `.workspace-main` 顶部并默认 `autoFocus`，左栏仅留资料库与选材；顶部两张 `.panel` 合并为单行紧凑切换条，移除静态 `.task-steps` | `960px` 窄窗直进 `#/draft`，粘贴框首屏居中获焦，主编辑区上移 ≥140px |
| **#2** | `DraftConversation.tsx:258-265, 376-385, 461-466` | 本地字数校验抛普通 `Error` 永久锁死全局 `draftLane`；无依赖 `useEffect` 空转 | 对齐前后端字符口径，只读 `select` 校验不匹配改抛可恢复 `Refusal` 且 `finish(slot, false)`；`461` 行补齐 `[reading, lane.busy, listWanted, next, metadataRefresh]` 依赖并加 `!hasPendingSourceChanges()` 守卫 | 预览含 ZWJ Emoji 会话绝不触发“退出重开应用”锁死；输入 `intent.note` 不再逐键空跑 `proceed` |
| **#3** | `Draft.tsx:375-381, 405-419, 493, 551-593`，`Home.tsx:140-148` | 切胶囊调 `memoryEdit()` 清屏丢上下文且对本地写稿无效；缺跨平台快捷键 | `editIntent` 仅失效旧 `quote`，保留已生成 `outcome` 与 `memory`/`insight`/`assistance`；胶囊标明端点意图并收折重复 `ReplyIntentFields`；`Home`/`Draft`/`Confirm` 统一支持 `(metaKey \|\| ctrlKey)+Enter` 与 `Esc` | 全程纯键盘完成“概览贴字 → 进起草 → 切胶囊不丢草稿与记忆 → 预览回车批准/`Esc` 撤回” |
| **#4** | `draftPaste.ts:1-15`，`Draft.tsx:92-137, 167` | 模块全局 `pendingPaste` 在非粘贴分支常驻敏感明文，同路由二次粘贴被吞 | 改为带订阅的一次性 store：已挂载 `Draft` 收到新粘贴自动切 `inputMode = "paste"` 即时消费置 `null`，并在卸载或 `hashchange` 离开 `#/draft` 时强制清空 | 会话模式下触发快捷粘贴即时回填并清内存；切去 `#/home` 后断言 `readDraftPaste() === null` |
| **#5** | `core.ts:1288-1292, 1330-1441`，`App.tsx:75-77`，`Draft.tsx:155, 175-180` | 10+ 写命令漏 `correlationId`；`stop()` 竞态；切窗误清纯粘贴草稿；配置失步 | `mutateDraftSource` 默认注入 `correlationId`；`startRuntimeEvents` 用 `sessionToken` 隔离 `stop()`；未绑定外部可变源的纯粘贴草稿豁免焦点对账清屏；`App` 同步重读 `configSnapshot()`，`Draft:155` 改走 `useSyncExternalStore` | 授权目录/新建记忆后无自回声报错且 `Home`/`Settings` 实时刷新；`Cmd+Tab` 切窗回焦不丢纯粘贴草稿 |
| **#6** | `styles.css:19-25, 54-59, 627, 951, 1039-1054`，`WorkspaceLayout.tsx:19-25`，`NavRail.tsx:15, 44` | 暗色撞色、亮色欠对比；抽屉无遮罩点击穿透且 `Esc` 绑局部；主题失忆 | 暗色 `--warn` 改 `#f08068`，亮色 `--accent` 提深至 `#9a5414`（白字 `5.75:1`、浅底 `4.93:1`），`--line-strong` 提至 `0.24`；抽屉加 `.workspace-backdrop` 并在 `window` 绑 `Escape`，去内层叠框、补齐过渡与主题 `localStorage` | 暗色告警一眼可辨，亮色全过 AA `4.5:1`；窄窗点遮罩或任意焦点按 `Esc` 关抽屉不穿透底层按钮 |

### 交叉互审修订要点

- **吸收暗色语义撞色与抽屉 `Esc` 焦点盲区**：补入模型 B 发现的 `styles.css:19,24` 暗色 `--accent` 与 `--warn` 同色致告警失辨，以及 `WorkspaceLayout.tsx:19,23` 将 `Escape` 绑在 `<aside>` 导致焦点留在触发按钮或主区时按 `Esc` 失灵的交互缺陷。
- **融合并纠偏运行时竞态与“切窗清草稿”归因**：吸收模型 B 指出的 `core.ts:1438-1440` 多实例 `stop()` 竞态、`core.ts:1426` `window.focus` 对账误伤及 `Draft.tsx:155` 非订阅快照撕裂；同时纠正直接削弱对账的隐患，明确根因是 `core.ts:1288-1292` 漏配写命令 `correlationId` 自回声 + `Draft.tsx:175-180` 未区分“纯粘贴草稿”与“外部可变源草稿”。
- **闭环 `DraftConversation.tsx:461-466` 微任务风暴修复**：合并模型 B 的显式依赖数组与模型 A 的 `!hasPendingSourceChanges()` 守卫，同时堵死敲字重渲染与外部变更待对账期两条微任务空转路径。
- **校准 `editIntent` 状态保留边界**：吸收模型 B 对“生成草稿后点胶囊即清屏”的场景还原，将 `Draft.tsx:375-381` 修复方案从“仅保留已选上下文”精确扩展为“同时保留当前已生成草稿 `outcome` 与选材上下文，仅使过期 `quote` 失效”。
- **剔除伪无障碍缺陷并守住 P0 熔断级 Bug**：删去模型 B 将 `button.primary:disabled` 发灰列为对比度违规的误判（WCAG 2.1 SC 1.4.3 明确豁免禁用控件），保留模型 B 漏检的 `DraftConversation.tsx:264,381` 本地字数校验异常永久锁死全局 `draftLane` 的 P0 阻断缺陷。

---

## 交叉互审 · Neon 独立修订与补充视角

### Neon R2 核心修订摘要

- **吸收模型 B 的两项 P0 级源码盲区**：纳入 `DraftConversation.tsx:264,381-382` 字数校验误触 `draftLane` 永久锁死，以及 `core.ts:1288-1292` 写命令漏配 `correlationId` 致本窗口回声自杀，并据此重排 Top 6 优先级。
- **吸收点击穿透与精确对比度数据**：补入 `WorkspaceLayout.tsx:22` 无遮罩导致点击主区收起抽屉时穿透误触危险按钮的交互隐患，并用精确 AA 实测值（`4.06:1` / `3.57:1`）及 `--line-strong` 边框过弱替换原模糊表述。
- **保留模型 A 独有高价值发现**：保留暗色 `--accent`/`--warn` 撞色（`styles.css:19,24`）、`WorkspaceLayout` `Esc` 仅绑 `<aside>`、`core.ts:1426,1438-1440` 多实例 `stop()` 误清与 `window.focus` 误清草稿、以及侧栏 `100vh - 150px` 双滚动条隐患。
- **去水与严控篇幅**：删去原稿次要项（如 `Draft.tsx:155` 非订阅快照细节、NavRail 折叠枝节）及末尾冗余追问，将 `DraftConversation` 空转与 `core.ts` 并发项按根因合并进 Top 6，确保全文紧凑无废话且严格控制在 2500 字以内。

<details>

<summary>展开 Neon R2 完整交叉修订稿（与 Carbon R2 双盲互审对照）</summary>



**硬结论摘要**
1. **高频起草主路径存在 3 处断流硬伤**：直接进 `#/draft` 时核心粘贴框被塞进左栏（`Draft.tsx:457,491`），在 `≤1250px` 窄窗下直接 `display: none` 隐身（`styles.css:1034-1037`）；快捷语气胶囊对主按钮无效且点选即炸毁已选上下文（`Draft.tsx:261-280,365-381`）；全链路缺失 `Cmd+Enter`、`Confirm` 键盘闭环与抽屉点击穿透防护（`Home.tsx:140-148`、`Draft.tsx:405-409,581-593`、`WorkspaceLayout.tsx:19-24`）。
2. **代码层存在 4 处 P0/P1 真实隐患**：`DraftConversation.tsx:264,381-382` 纯本地字数校验异常会误把全局 `draftLane` 永久锁死逼用户重启；`draftPaste.ts:1-15` 在非粘贴分支与同路由下导致敏感原文滞留内存或被吞；`core.ts:1288-1292,1330-1441` 漏配写命令 `correlationId` 引发本窗口回声自杀，且多实例共享状态与 `window.focus` 易误清草稿；`App.tsx:75-77` 永不刷新 `configSnapshot()`。
3. **视觉尚未达 Tier B 工作台基准**：暗色 `--accent`（`#e5b368`）与 `--warn`（`#ebb363`）肉眼撞色（`styles.css:19,24`），亮色 `--accent`（`#b86b24`）主按钮白字 `4.06:1`、选中态 `3.57:1` 均未过 AA 线（`styles.css:54-59`）；顶部两张单控件 `.panel` 与静态步骤条吃掉近 280px 首屏，窄窗抽屉无遮罩且双层叠框。

## 1. “真的顺手好用吗？”（高频核心流 UX 尸检）

- **唤起与粘贴断流、窄窗吞输入框**（`Home.tsx:140-148`、`Draft.tsx:402,457,491`、`styles.css:933,1034-1037`）：概览页 `#quick-draft-paste` 无 `autoFocus` 且未监听 `Cmd/Ctrl+Enter`，贴完必须摸鼠标点「去起草」。直接点导航进 `#/draft`（`paste === null`）时，`autoFocus` 为 `false`，且整个 `pastePanel` 被塞进仅 `205px` 宽的左栏 `sources`；窗口 `≤1250px`（笔记本分屏或高 DPI 缩放）时该栏直接 `display: none`，首屏只剩意图表单，彻底找不到输入框。
- **快捷语气胶囊「假换语气、真清屏」且控件重复**（`Draft.tsx:261-280,365-381,412-437,493`）：`QUICK_INTENTS` 紧贴主按钮「写一版草稿」上方，但 `write()` 根本不传 `intent`（仅端点路径 `describe()` 读取），导致点胶囊按主按钮输出纹丝不动。更糟的是 `editIntent()` 直接调 `memoryEdit()`，将已选 `memory`/`insight`/`assistance` 与当前 `outcome` 全部清空；且同屏下方又叠 `<ReplyIntentFields>`，与胶囊重复控制同一状态。
- **键盘流断裂与抽屉点击穿透误触**（`Draft.tsx:405-409,551-605,650,663`、`WorkspaceLayout.tsx:19-24`）：`Draft.tsx:406` 硬编码 `ctrlKey && !metaKey`，macOS 下 `Cmd+Enter` 失效，也缺少直达端点的组合键（如 `Cmd/Ctrl+Shift+Enter`）；`Confirm` 面板弹出后焦点未移至主确认按钮，且不支持 `Esc` 放弃。`WorkspaceLayout` 的 `Esc` 监听绑在 `<aside>` 内，焦点在主区时失效；且抽屉无遮罩，靠 `.workspace-main` 冒泡 `onClick` 收起，点主区关抽屉时若落点在「确认，开始生成」或「丢掉这次准备」上会**穿透误触**。生成后 `Draft.tsx:402,650` 双 `autoFocus` 抢焦，复制成功后（`663` 行）无状态复位。

## 2. 代码级真实 Bug、内存泄漏与隐私/安全隐患

- **只读预览校验异常误触发全局通道永久锁死（P0）**（`DraftConversation.tsx:264,381-382`，同见 `275,298,300,320,323`）：前端用 `Array.from(row.body).length` 强校验后端 `value.total_chars`，遇到复合 Emoji 或 UTF-16/码点口径差异即抛普通 `Error`。该异常落入 `perform` 的 `catch`（`264` 行）后，因非 `Refusal`/`DraftSourceChangedError`，直接执行 `draftLane.finish(slot, true)` 将全局 `draftLane` 永久置为 `uncertain`，逼用户重启 App。
- **敏感粘贴原文内存驻留与同路由吞粘贴（P0 隐私）**（`draftPaste.ts:1-15`、`Draft.tsx:110,119,131,167`）：`pendingPaste` 仅在 `OrdinaryDraft` 挂载后的 `useEffect` 清理。若 `#/draft` 处于 `conversation`/`scoped`/`DraftResume` 分支或挂载前切走路由，私密原文永不释放并在切回粘贴模式时幽灵回填；若已在 `#/draft` 再次触发 `openDraftFromPaste`，`hash` 不变不触发重挂载，新粘贴直接被吞。
- **写命令漏配 `correlationId` 致本窗口回声自杀 + 运行时状态串扰**（`core.ts:1288-1292,1316-1348,1426,1438-1440`、`Draft.tsx:170-181`）：`runtimeCommands` 仅列 11 个命令，漏掉 `create_memory`、`create/edit_assistance_goal`、`act_assistance_item`、`ignore/recompute_local_insight`、`configure_user_endpoint` 等写命令；后端广播 `soul-runtime-change` 时 `own()` 因 `correlation_id === null` 将自身写入误判为外部并发写，触发后续读取抛 `DraftSourceChangedError`。此外 `startRuntimeEvents()` 共享模块级单例，StrictMode 双挂载旧 `stop()` 会误清 `runtimeReconciliationPending`；`window.focus` 触发 `reconcile()` 若遇远端无关 `sequence` 递增，会经 `Draft.tsx:175-180` 直接清空刚生成的草稿。
- **无依赖 `useEffect` 微任务空转与顶层配置失步**（`DraftConversation.tsx:461-466`、`App.tsx:75-77`、`Home.tsx:100-124`）：`DraftConversation.tsx:461` 漏写依赖数组且 `462` 行未检查 `hasPendingSourceChanges()`，输入每字符或待对账态下均重复排队微任务调用 `proceed()`。`App.tsx:75` 初始化后只重读 `sessionStatus()` 不重读 `configSnapshot()`，导致授权/端点状态永久陈旧；`Home` 未订阅 `subscribeDraftSource` 且静默吞错（`106` 行）致异常时永卡「读取中…」。

## 3. 视觉与 `craft-ui` v4.1 审美找茬

- **暗色语义撞色、亮色对比度不达 AA 线**（`styles.css:19,24,54-59,238,263-275,333,670`）：暗色 `--accent`（`#e5b368`）与 `--warn`（`#ebb363`）色相明度几乎重合，告警/拒答与主态无法区分。亮色 `--accent`（`#b86b24`）在主按钮白字仅 `4.06:1`、选中胶囊与当前导航仅 `3.57:1`、`--bg` 链接 `3.73:1`（全低于 AA `4.5:1`）；`--line-strong` 在亮/暗面板仅 `1.42:1`/`1.61:1`，输入框边界发飘。
- **首屏卡片套卡片、低信噪比挤压密度**（`Draft.tsx:111-125,490`、`styles.css:741-748,1039-1054`）：顶部为单个 `<select>` 和单个按钮连叠两块大圆角 `.panel`，再叠 4 颗不可交互的 `.task-steps` 静态胶囊，消耗近 280px 首屏高度；窄窗抽屉 `aside` 自带边框阴影与 `20px` padding，内部又套 `.panel` 形成双层套娃。
- **动效硬切、布局溢出与主题失忆**（`styles.css:621-632,951,1034-1054`、`NavRail.tsx:15,43-46`）：抽屉 `display: none/block` 与 `.nav-tools-toggle::after` 旋转均无 `transition`；侧栏 `max-height: calc(100vh - 150px)` 硬编码，顶部有告警条时撑出双滚动条；暗/亮主题未落 `localStorage`，重启即丢失。

## 4. Top 6 按 ROI 排序的最小外科优化清单

| 排序 | 精确位置 | 根因 | 最小改法 | 验收方式 |
| :--- | :--- | :--- | :--- | :--- |
| **#1 (P0)** | `Draft.tsx:111-125,402,457,491` | `paste === null` 时粘贴框被塞进左栏，`≤1250px` 隐身；顶部两块单控件 `.panel` 占屏 | `pastePanel` 固定在主栏顶部且默认 `autoFocus`，左栏仅留资料库/选材；顶部两张 `.panel` 合并为单行紧凑分段切换条 | 900–1024px 窄窗直接点导航进 `#/draft`，首屏居中立即可见粘贴框并获焦，首屏上移 ≥140px |
| **#2 (P0)** | `DraftConversation.tsx:258-265,376-385,461-466` | 只读预览字数校验抛普通 `Error` 误触发 `uncertain` 永久锁死；`useEffect` 缺依赖空转 | 将本地校验移出 `uncertain` 熔断（纯只读步骤异常传 `false` 并统一字符口径）；`461` 行补齐依赖并守卫 `!hasPendingSourceChanges()` | 含复合 Emoji 的会话片段校验失败仅报可恢复提示，绝不锁死重启；输入备注不再逐键触发 `proceed` |
| **#3 (P0)** | `Draft.tsx:375-381,405-419,493,551-593`<br>`Home.tsx:140-148`<br>`WorkspaceLayout.tsx:19-24` | 切胶囊清屏毁上下文；缺跨平台快捷键、`Confirm` 键盘闭环与全局 `Esc` | `editIntent` 仅失效旧 `quote`，保留 `memory`/`insight`/`assistance` 与草稿；统一 `(metaKey\|\|ctrlKey)&&Enter`（`Shift` 走端点）；`Confirm` 主按钮 `autoFocus` 且支持 `Esc`；`WorkspaceLayout` 改用 `window` 级 `Esc` | 全程纯键盘完成：Home 贴字 `Cmd/Ctrl+Enter` → 切胶囊不丢上下文 → 预览 `Enter` 批准 / `Esc` 撤回 |
| **#4 (P0)** | `draftPaste.ts:1-15`<br>`Draft.tsx:92-137` | 模块全局明文在非粘贴分支永不释放，同路由二次唤起吞粘贴 | 改为带版本号的轻量 external store，在 `Draft` 顶层消费并立即置 `null`；新粘贴自动切回 `paste` 模式；离开 `#/draft` 时强制清空 | 会话模式下触发粘贴立即切回并回填；切至 `#/home` 后断言 `readDraftPaste() === null` |
| **#5 (P1)** | `core.ts:1288-1292,1330-1441`<br>`App.tsx:75-77`<br>`Home.tsx:100-124` | 写命令漏 `correlationId` 致回声自杀；多实例 `stop()` 误清状态；`configSnapshot` 永不刷新 | 所有走 `mutateDraftSource` 的写命令默认签发 `correlationId`；`startRuntimeEvents` 加 `activeSessionToken` 隔离 `stop()`；`App.tsx:76` 改为 `Promise.all([configSnapshot(), sessionStatus()])`，`Home` 订阅数据源并展示可重试错态 | 授权目录/建记忆后切回概览状态实时同步且零 `DraftSourceChangedError`；StrictMode 双挂载无状态误清 |
| **#6 (P1)** | `styles.css:19-25,54-59,621-632,1039-1054`<br>`WorkspaceLayout.tsx:22`<br>`NavRail.tsx:15,43-46` | 暗色主/告警撞色、亮色 AA 不达标；抽屉点击穿透误触且双层叠框；动效硬切与主题不持久 | 暗色 `--warn` 改 `#f08068`，亮色 `--accent` 改 `#9a5414`、`--line-strong` 提至 `0.24`；抽屉加 `.workspace-backdrop` 阻断穿透并去掉内层 `.panel` 边框；补齐过渡动效并将主题写入 `localStorage` | 暗色告警一眼可辨，亮色主按钮与选中态对比度 ≥ `4.5:1`；点抽屉外不误触底下按钮；重启保持主题 |

### 交叉互审修订要点
- **吸收模型 B 的两项 P0 级源码盲区**：纳入 `DraftConversation.tsx:264,381-382` 字数校验误触 `draftLane` 永久锁死，以及 `core.ts:1288-1292` 写命令漏配 `correlationId` 致本窗口回声自杀，并据此重排 Top 6 优先级。
- **吸收点击穿透与精确对比度数据**：补入 `WorkspaceLayout.tsx:22` 无遮罩导致点击主区收起抽屉时穿透误触危险按钮的交互隐患，并用精确 AA 实测值（`4.06:1` / `3.57:1`）及 `--line-strong` 边框过弱替换原模糊表述。
- **保留模型 A 独有高价值发现**：保留暗色 `--accent`/`--warn` 撞色（`styles.css:19,24`）、`WorkspaceLayout` `Esc` 仅绑 `<aside>`、`core.ts:1426,1438-1440` 多实例 `stop()` 误清与 `window.focus` 误清草稿、以及侧栏 `100vh - 150px` 双滚动条隐患。
- **去水与严控篇幅**：删去原稿次要项（如 `Draft.tsx:155` 非订阅快照细节、NavRail 折叠枝节）及末尾冗余追问，将 `DraftConversation` 空转与 `core.ts` 并发项按根因合并进 Top 6，确保全文紧凑无废话且严格控制在 2500 字以内。



</details>
