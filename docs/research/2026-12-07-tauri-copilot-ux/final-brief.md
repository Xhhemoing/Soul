<!--
- Model: 4 Carbon
-->

---

## 1. 一锤定音

1. **架构定盘**：2026 桌面端隐私 AI 起草的最优解是**“纯 Rust 无窗后台守护（`<15MB`）+ 系统原生非激活三行 HUD（`<40ms`）+ 本地语义假名账本”**，只取 Granola 静默底稿、Raycast 键盘瞬时流与 Cursor 单键采纳的底层基因。
2. **心流闭环**：后台仅对显式授权源做零出网预脱敏（规避 [Granola 窃听集体诉讼](https://btlaw.com/en/insights/alerts/2026/what-the-granola-class-action-means-for-companies-building-and-deploying-conversation-capture-tools)）；前台靠**琥珀色锁标原位预览 + `↵` 单次批准 + 流式逆映射写剪贴板 + 手按 `Cmd+V` 落字待发**，`<3s` 走完且零触发 [macOS 27.3 高危权限蓝标](https://www.macrumors.com/2026/11/16/macos-27-3-full-desk-access/)。
3. **分歧总裁决**：经 Round 3 联网核实，一刀砍掉“销毁 WebView 按需冷建”（冷启实测 377ms）、废除“默认模拟粘贴”（常驻蓝标劝退）、禁塞“主进程 ONNX 小模型”（常驻 800MB），确立零概率模型热路径。

## 2. 硬核对比

| 方案维度 | 后台资源与唤起延迟 | 脱敏精度与出网边界 | 落字心流与权限摩擦 | 致命短板 / 破局收益 |
| :--- | :--- | :--- | :--- | :--- |
| **手工查替 / 离线台**（[`pii-gui`](https://github.com/sophia486/pii-gui)） | 独立大窗；INT8 耗时 **573.9ms/1k tok** | 离线零出网；手工替换漏 1 处即泄密 | 切窗→查替→复制→回粘（6+ 步） | 批处理思维，彻底打断 `<3s` 回复心流 |
| **Raycast V2 / Cursor** | Raycast 重度占 [1.55GB](https://www.reddit.com/r/raycastapp/comments/15lvc27/performance_issues/)；Cursor 逐键上云 | [Raycast BYOK 进付费墙](https://manual.raycast.com/ai/bring-your-own-key)；[Cursor BYOK 仍过其后端](https://originshq.com/feeds/cursor-alternatives-on-premise-ai-coding/) | 跨应用读取依赖辅助与自动化权限 | 击穿“未批零出网”与直连无中转红线 |
| **Granola / 标准 Tauri** | Tauri 空窗 macOS **59.5MiB**、Win11 **142MB**，冷启 **377ms** | Granola 静默抓系统音频且默认训模 | 标准窗 macOS [`focusable:false` 抢焦](https://github.com/tauri-apps/tauri/issues/14102) | 招致 ECPA/CIPA 集体诉讼（`3:26-cv-07926`） |
| **推荐破局方案** | 纯 Rust 后台 `<15MB`；原生 HUD `<40ms` | 批准前 **0 字节出网**；假名账本 `<0.5ms` 回填 | `唤起 → ↵ 批准 → Cmd+V 落字`（0 高危权限） | 零真值出境、不丢宿主焦点、肌肉记忆闭环 |

## 3. 非共识洞察、真实证据锚点与明确否决的废案

- **Round 3 三大 `[DISPUTE]` 联网查证裁决**：
  1. **WebView 内存与 `<40ms` 首帧（判 B 路“销毁冷建”物理破产）**：macOS 27.2 实测 Tauri 2.12 空窗占 **59.5 MiB**、冷启首帧中位数 **377ms**，且隐藏启动时 WebKit 5 次全出现 20s 零帧挂起（[Woliński 2026-11](https://wolinski.com/blog/tauri-vs-electron-ipc-memory.html)）；Win11 空闲占 **142 MB**（[Dawloom 2026-10](https://dawloom.com/blog/tauri-vs-electron-vs-wpf-benchmark/)）。**裁决**：严禁按键冷建 WebView；守 `<25MB` + `<40ms` 必须弃用 WebView，改写**系统原生非激活面板**（macOS `NSPanel` `NonactivatingPanel` / Win32 Layered Window）。
  2. **模拟粘贴 vs 手按 `Cmd+V`（判 A 路胜，废除默认模拟按键）**：macOS 27.3 拆出 `System & App Protection Override`，跨应用按键注入强制弹红字高危警告、逐目标 App 密码/Touch ID 审批，且控制期间菜单栏常驻不可关闭蓝标（[Apple 官方文档](https://support.apple.com/en-us/149699)）。**裁决**：默认固定为“写剪贴板 + 收起面板归还焦点 + 手按 `Cmd+V`”，自动粘贴降为窄域实验室开关。
  3. **陌生中文实体脱敏（双杀主进程小模型与静态死词典）**：Rust 跑 INT8 GLiNER2 仍需 ~60MB 运行时 + 283–582MB 权重、常驻 **~800MB RAM**、CPU 推理 **150–250ms** 且多语种 F1 仅 **0.86**（[Rust GLiNER2 实测](https://users.rust-lang.org/t/building-a-production-multilingual-pii-detection-system-in-rust-with-gliner2/139964)）；Presidio 企业精确率仅 **22.7%**（每 1 真伴 3.4 假，[anonym.legal](https://anonym.legal/blog/false-positive-tax-pii-detection-precision-2025)）。**裁决**：热路径零模型，后台从授权通讯录/邮件头/中文称谓（`X总/项目Y`）增量自建 SQLite 词典，配合 HUD `Tab` 1 键补锁永久入库。
- **两大非共识洞察**：① **语义保真假名 + 流式逆映射**：用 `aho-corasick` 将 `王总 / 18.5万` 映射为 `<联系人A_高管>`、`<金额_十万级>`，保留职级与量级供云端拿捏语气，流式吐字时本地 `<0.5ms` 还原真值；② **琥珀色锁标即审批**：三行 HUD 原位高亮锁标胶囊，视线一扫按 `↵` 即完成合规单次批准。
- **三大硬边界与三项否决废案**：死守**未按 `↵` 前 0 字节出网（直连无第三方中转）、仅读显式授权源（[`nextmail`](https://github.com/nextmail-dev/nextmail/blob/main/docs/project.md) 式 `keyring` + 慢 I/O 剥离写锁）、物理剥离发送键（止步落字待发）**；明确否决 **① 主进程捆绑本地 LLM/Presidio/ONNX NER**、**② 后台静默预请求云端或双栏 Diff 审批大窗**、**③ 全局 AX 树轮询与目标 App DOM 悬浮球注入**。

## 4. 下一步具象可拍板选项

1. **选项 A（首推拍板）：纯 Rust 守护 + 系统原生非激活 HUD（2 周 MVP）**
   - **日常用法**：停在飞书/邮件按 `Opt+Space`（`<30ms` 浮出三行原生面板，宿主焦点与输入法不丢）→ 扫一眼琥珀色锁标（漏词 `Tab` 补锁），敲 3 字意图按 `↵` 批准 → `<1.2s` 流式还原真值入剪贴板并收起 → `Cmd+V` 落字待发。
   - **产出物与代价**：`<5MB` 单二进制（假名账本 + 原生 `NSPanel`/Win32 HUD + `mitmproxy` 零越界红队脚本）；需写 ~600 行双端原生 UI 代码，放弃复杂 CSS 动效。
2. **选项 B（快速妥协）：Tauri v2 + `tauri-nspanel` 常驻预热单窗（1 周快验）**
   - **日常用法**：同选项 A 三步零权限流，前端用 Web 组件快速验证锁标胶囊交互。
   - **产出物与代价**：基于 [`tauri-nspanel`](https://github.com/ahkohd/tauri-nspanel) 的跨端包；须常驻隐藏 WebView 保 `<40ms` 唤起，空闲内存放宽至 **macOS ~60MB / Win11 ~142MB**。
3. **选项 C（高敏增强）：选项 A 底座 + 按需子进程 ONNX 扫漏插件（4 周律所版）**
   - **日常用法**：日常短回复走选项 A；遇陌生客户长文按 `Cmd+Shift+L` 拉起独立子进程跑 INT8 GLiNER 扫漏，阅后即杀进程释放内存。
   - **产出物与代价**：主程序 + 可卸载 [`gline-rs`](https://github.com/fbilhaut/gline-rs) 扩展包；首次下载 ~350MB 权重，深度扫描单次多耗 200–500ms。
