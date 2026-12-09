<!--
- Model: 4 Neon
-->

---

### ① 野外真痛点与土办法

- **静默失灵比弹窗更致命**：[r/ArtificialInteligence 实测反馈](https://www.reddit.com/r/ArtificialInteligence/comments/1r05e7g/granola_ai_is_still_the_best_regarding_meeting/) 中，多名用户吐槽 Granola“零打扰无机器人录制”常无报错静默失效（某创始人实测仅约 60% 通话产出笔记，且缺失说话人区分）；另在 [职场伦理讨论](https://www.reddit.com/r/ArtificialInteligence/comments/1lxndp8/ethics_of_using_ai_notetaking_apps_at_work/) 中，无感后台抓取易触发双方同意法与 HR 投诉。
- **“像魔法”反噬隐私信任**：[r/raycastapp](https://www.reddit.com/r/raycastapp/comments/1iiigg0/raycast_focus_privacy_concerns/) 用户因 Raycast 通过辅助功能静默读取浏览器私密窗口 URL 而产生强烈不安；[r/cursor](https://www.reddit.com/r/cursor/comments/1mg82wr/how_do_i_enable_cursor_privacy_mode_to_not_send/) 吐槽即便只想测本地模型，也必须先建号才能看到 Privacy Mode 开关。
- **审批掉进孤岛或沦为“橡皮图章”**：[r/AI_Agents](https://www.reddit.com/r/AI_Agents/comments/1yct7d6/an_ai_approval_nobody_sees_in_time_is_the_same_as/) 与 [Squirro 复盘](https://squirro.com/squirro-blog/human-in-the-loop-ai-agent-approval) 指出，把审批丢进独立 Dashboard 没人看，只给动作摘要不给原文与脱敏对照会让用户盲点通过；[Superhuman 评论](https://www.producthunt.com/products/superhuman/reviews) 也曝出快节奏操作下易将内部 comment 误发成对外邮件。
- **现存野路子土办法**：
  1. **剪贴板/粘贴拦截**：[SafePaste AI](https://www.reddit.com/r/ChatGPT/comments/1tt76io/i_made_a_chrome_extension_that_autoredacts/) 等扩展在 `Cmd+V` 进大模型前本地正则替换 PII；
  2. **本地可逆脱敏代理/工作台**：Rust 代理 [askalf/cordon](https://github.com/askalf/cordon) 在请求发往 OpenAI/Anthropic 前按 Luhn/mod-97 校验卡号、邮箱、密钥并替换为占位符（fail-closed），回包自动还原；Tauri 2 应用 [sophia486/pii-gui](https://github.com/sophia486/pii-gui) 用本地正则 + ONNX 实现 `Text <-> PII` 逐项勾选复审；
  3. **硬锁原生草稿箱**：[r/AI_Agents 实战](https://www.reddit.com/r/AI_Agents/comments/1v5r9bp/design_decision_i_keep_coming_back_to_ai_drafts/) 将“只写草稿箱、永不调发送 API”写死为不可配置红线，由人在原生客户端按最后一下发送。

### ② 标杆方案硬对比

| 标杆方案 | 后台同步 / 唤起 | 脱敏与隐私边界 | 1–2 步复审心流 | 野外实测硬伤 |
|---|---|---|---|---|
| **Tauri v2 + NSPanel** ([tauri-nspanel](https://github.com/ahkohd/tauri-nspanel) / [pii-gui](https://github.com/sophia486/pii-gui)) | 托盘常驻 + 非激活浮窗，支持跨所有 Space 悬浮 | 本地 Rust 引擎 + ONNX/正则，数据零出境 | 浮窗内直接勾选脱敏项并单键导出/回写 | 原生 API 抢焦点；Win 托盘 WebView2 常驻 ~295 MB |
| **Raycast AI** ([Quick AI](https://manual.raycast.com/ai/quick-ai) / [AI Commands](https://manual.raycast.com/ai/ai-commands)) | 全局快捷键或双击右 Shift 唤起 Quick Fix | 本地读取屏幕文本但 AI 请求仍中继云端模型 | 主动作设 `Enter` 直贴当前应用或进剪贴板 | 依赖辅助功能触发系统级强警示；Quick Fix 强绑官方额度 |
| **Granola** ([Recipes](https://www.granola.ai/blog/ai-follow-up-email-granola-recipes) / [Convo 评测](https://www.itsconvo.com/blog/granola-ai-review)) | 日历同步 + 本地系统音频无机器人抓取 | 无会议 Bot，但转写/增强依赖云端 | 会后用 Recipes 生成跟进邮件再手动复制粘贴 | 静默漏录率高（~40% 失手案例）；会中无实时辅助 |
| **Cursor** ([Learn Cursor](https://www.learncursor.dev/tracks/design-engineer-interview/design-engineer-motion-and-interaction/design-engineer-motion-and-interaction--design-engineer-motion-and-interaction-s4--l3) / [Forum](https://forum.cursor.com/t/can-we-turn-off-accept-reject-step/120192)) | 行内流式补全 + `Cmd+K` 就地生成 | Privacy Mode 承诺零数据留存，但代码仍过云端 | 红绿 inline diff，单键 Accept / Reject 对称操作 | 大批量改动产生审批疲劳；Diff 视图偶发按钮失效 |

### ③ 平台/技术真限制

1. **macOS 27.3 跨应用注入遭遇“9 次点击恐吓墙”与沙盒拒审**：2026-11 的 macOS 27.3 beta 2 将原辅助功能拆出 **System & App Protection Override**，新授权需 **9 次点击 + 红色警告页 + 密码/Touch ID**，且每次跨应用粘贴都在菜单栏亮起蓝色监控灯（[dev.to 实测](https://dev.to/alanwest/macos-273-accessibility-warning-keeps-popping-up-dont-reset-your-permissions-55nj)、[r/macapps](https://www.reddit.com/r/macapps/comments/1y9b3sv/macos_273_new_accessibility_permission_warning_is/)）。Mac App Store 更以 **Guideline 2.4.5** 直接拒审带辅助功能直贴的沙盒应用（[Apple Developer Forums #862234](https://developer.apple.com/forums/thread/862234)）。此外，未获授权时 `CGEventPost` 会静默丢弃按键事件而不报错（[computer-use-mcp](https://github.com/zavora-ai/computer-use-mcp/blob/main/CHANGELOG.md)）。
2. **Tauri v2 抢焦点、托盘内存泄漏与 Wayland 断点**：macOS 上 `tao` 启动必调 `NSApplication.activateIgnoringOtherApps(true)` 抢焦点（[tauri#15017](https://github.com/tauri-apps/tauri/issues/15017)），`focusable: false` 点击仍抢焦点（[tauri#14102](https://github.com/tauri-apps/tauri/issues/14102)），必须用 [ahkohd/tauri-nspanel](https://github.com/ahkohd/tauri-nspanel)（`NSWindowStyleMaskNonactivatingPanel` + 主线程派发，[syncfu 实践](https://github.com/Zackriya-Solutions/syncfu/blob/main/progress.txt)）。Windows 关窗到托盘后 `msedgewebview2.exe` 仍常驻 **~295 MB**（Rust 壳仅 ~38 MB），需显式 `controller.Close()` 卸载（重开 ~0.3s）或 `TrySuspend()`（[kiri#168](https://github.com/libracoder/kiri/issues/168)）。Linux Wayland 下 `tauri-plugin-global-shortcut` 回调失效（[plugins-workspace#3267](https://github.com/tauri-apps/plugins-workspace/issues/3267)）。
3. **纯规则脱敏必然漏网**：[askalf/cordon](https://github.com/askalf/cordon) 明确指出无本地 NER 时，散文中的人名与自由格式地址会直接穿透，必须叠加“已知联系人/主题实体白名单”或本地量化 ONNX 模型兜底。

### ④ 2 条非共识发现

1. **放弃“默认跨应用 1 步直贴”，用“默认原生草稿箱/剪贴板就绪 + 脱敏胶囊预览”反而摩擦更低**：在 macOS 27.3 权限恐吓流与 MAS 2.4.5 拒审双重挤压下，强推类似 Raycast Quick Fix 的跨应用直接覆写会吓跑隐私敏感用户。严格对齐 Soul 红线的最优解是：后台零抢焦完成“本地脱敏 → 起草 → 可逆还原预览”，在非激活浮窗中单屏展示 **脱敏字段胶囊 + 草稿正文**，`Enter` 单次批准即写入原生草稿箱或剪贴板（零 Accessibility 权限、零蓝灯焦虑），把 `Cmd+V` 或原生客户端“发送”保留为最后一道物理安全阀。
2. **“零打断”的反面不是“彻底隐身”，而是“微弱确定性心跳 + 对称瞬时拒绝”**：Granola ~40% 静默失灵案例证明“完全无感”会彻底摧毁专业信任；[Learn Cursor 交互复盘](https://www.learncursor.dev/tracks/design-engineer-interview/design-engineer-motion-and-interaction/design-engineer-motion-and-interaction--design-engineer-motion-and-interaction-s4--l3) 则指出用户排斥的不是复审，而是“慢速拒绝”。因此后台同步绝不能纯静默，而应在托盘/非激活 NSPanel 保留极轻的状态锚点（同步中 / 已脱敏待审 / 异常即显性报错），并让 **批准（`Enter`）与丢弃（`Esc`）具备完全一致的 1 键瞬时退场速度**，才能真正守住 1–2 步零阻尼心流。
