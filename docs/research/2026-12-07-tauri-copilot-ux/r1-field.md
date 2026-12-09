<!--
- Model: 4 Neon
-->

---

### ① 野外真痛点与土办法

- **手工脱敏的剪贴板地狱**：律师与顾问受限于保密义务（如 ABA Formal Opinion 512、HIPAA），当前主流土办法仍是「文档内手动查找替换占位符 → 复制进 AI → 人工把占位符还原回草稿」；30 页文件里同一人名可出现 40 处，漏改 1 处即整份失效（[r/Entrepreneurs](https://www.reddit.com/r/Entrepreneurs/comments/1t848kv/how_to_use_ai_on_confidential_documents_without/)）。2026 年末社区新冒出的本地脱敏还原原型仍逃不开反复切窗复制，且因怕漏检必须二次人工核对（[r/AIToolBench](https://www.reddit.com/r/AIToolBench/comments/1xyiesx/using_ai_for_client_emails_looking_for_testers/)）。
- **高召回低精度的“误报税”**：Microsoft Presidio 在多语种企业数据上实测精确率仅 **22.7%**（每抓 1 个真 PII 伴生 3.4 个误报），且校验和规则在上下文检查前就给满分 `1.0`（Presidio `#1071`，[anonym.legal](https://anonym.legal/blog/false-positive-tax-pii-detection-precision-2025)）。审阅脱敏预览变成“从 4 条告警里删 3 条误报”，直接摧毁 1 步心流。
- **“无感黑盒”反噬信任与合规**：Raycast Focus 借辅助功能/自动化读取当前网页域名，引发用户“像黑魔法在后台监视”的强烈戒心（[r/raycastapp](https://www.reddit.com/r/raycastapp/comments/1iiigg0/raycast_focus_privacy_concerns/)）；Granola 主打“无 Bot 静默抓系统音频”，却在免费/商业版默认开启 AI 训练且默认不通知参会人，2026-07-30 遭联邦窃听法与 CIPA 集体诉讼（`Chamberlain v. Granola, Inc.`，[Computerworld](https://www.computerworld.com/article/4206255/granola-lawsuit-raises-concerns-over-ai-note-taking-app-privacy.html)、[Scribbl](https://scribbl.co/post/is-granola-ai-safe)）。

### ② 标杆方案硬对比与重型方案否决

| 标杆 | 核心交互机制 | 实测资源/性能 | 隐私与红线短板 | 可复用交互资产 |
|---|---|---|---|---|
| **Tauri v2**（`nextmail` / `pii-gui`） | 单二进制 + 系统 WebView + Rust 后台同步 | 安装包 **1.05 MB**（Electron 106.1 MB），但 Win11 空闲内存 **142 MB** 逼近 Electron 的 149 MB（[Dawloom](https://dawloom.com/blog/tauri-vs-electron-vs-wpf-benchmark/)） | macOS `focusable:false` 仍抢焦点（[#14102](https://github.com/tauri-apps/tauri/issues/14102)） | Rust 进程内同步 + `keyring` 存凭据 + 慢 I/O 剥离写锁（[nextmail](https://github.com/nextmail-dev/nextmail/blob/main/docs/project.md)） |
| **Raycast (V2)** | 全局快捷键呼出 + 剪贴板回填 | V2 去原生后遭实测吐槽占 **1.5 GB RAM**、冷启 **5–6s**（[r/raycastapp](https://www.reddit.com/r/raycastapp/comments/1x063q7/whats_been_the_worst_thing_about_raycast_for_you/)） | BYOK 进付费墙；跨应用读取依赖高危辅助权限 | 1 键呼出 + 纯文本默认粘贴肌肉记忆 |
| **Granola** | 后台静默采集 + 事后增量增强 | 无 Bot 零打断捕获 | 默认训模 + 缺显式知情告知致诉（[Scribbl](https://scribbl.co/post/is-granola-ai-safe)） | 后台静默就绪、前台只在复审时浮出 |
| **Cursor** | 行内 Diff + 整块批准 + `Cmd+Z` 撤回 | 补全极快，但逐块审批易疲劳（[r/cursor](https://www.reddit.com/r/cursor/comments/1m73jsk/top_features_that_set_cursor_apart_mine_are/)） | Privacy Mode 仍经其后端拼 Prompt（含 BYOK，[Cursor Forum](https://forum.cursor.com/t/concerns-about-privacy-mode-and-data-storage/5418/6)） | 单次整块批准（Accept All）+ 1 键可逆回滚（[r/cursor](https://www.reddit.com/r/cursor/comments/1lzwn3p/some_hero_should_build_a_cursorlike_track_changes/)） |

**明确否决（不适配本地单二进制）**：
1. **Python/Docker + Presidio Sidecar**：体积与依赖爆炸、22.7% 精确率拖垮复审，破坏零配置单二进制分发。
2. **本地常驻 7B+ 大模型起草（Ollama 等）**：硬性抬高 16GB+ RAM 门槛，且起草质量仍弱于云端前沿模型（[r/Entrepreneurs](https://www.reddit.com/r/Entrepreneurs/comments/1t848kv/how_to_use_ai_on_confidential_documents_without/)）。
3. **`CGEvent` 模拟按键自动粘贴/点击发送**：撞墙 macOS 27.3 权限红标，且在机制上破坏 Soul「只起草不发送」红线。

### ③ 平台/技术真限制

- **macOS 27.3 权限硬墙**：辅助功能已被拆出高危 **System & App Protection Override**，取消拖拽加白名单，`kAXTrustedCheckOptionPrompt` 与 `CGEventTap` 在 27.3 beta 失效或强制按应用授权，且跨应用操控时菜单栏常驻不可关闭的警示标（[dev.to](https://dev.to/alanwest/macos-273-accessibility-warning-keeps-popping-up-dont-reset-your-permissions-55nj)、[Apple Forums](https://developer.apple.com/forums/thread/857997)）。
- **Tauri 浮窗与 Wayland 断点**：Tauri v2 尚无原生 `NSPanel` 窗口类型，`tauri-nspanel` 仍难彻底防抢焦点（[#13034](https://github.com/tauri-apps/tauri/issues/13034)）；Linux Wayland 下全局快捷键长期卡在上游（[#3578](https://github.com/tauri-apps/tauri/issues/3578)），COSMIC 桌面实测 Tauri 2.12.4 剪贴板复制粘贴直接卡死（[openidea#4532](https://github.com/l0ng-ai/openidea/issues/4532)）。
- **零打断同步与本地锁上限**：Gmail API 单用户配额硬顶 **6,000 units/min**（开计费也无法抬高），增量同步必须走 `users.history.list`（2 units）并兜底 404 全量重扫（[Google Dev Forums](https://discuss.google.dev/t/clarification-on-gmail-api-per-user-rate-limit-6-000-units-min-and-cloud-billing-impact-for-initial-mailbox-sync/407291)、[Nylas](https://developer.nylas.com/docs/cookbook/email/gmail-api-pagination-sync/)）；IMAP IDLE 每个文件夹占 1 条长连接且受连接数上限约束（[AI Emaily](https://aiemaily.com/blog/gmail-api-vs-imap)）。SQLite WAL 仍为单写者架构，网络/MIME 解析若持锁即抛 `SQLITE_BUSY`（[r/rust](https://www.reddit.com/r/rust/comments/1sexpau/sqlite_database_is_locked_with_multiple_apps/)、[nextmail](https://github.com/nextmail-dev/nextmail/blob/main/docs/project.md)）。

### ④ 2条非共识发现

1. **「可逆标签替换」碾压「涂黑脱敏」，且 Rust 规则 + 轻量 INT8 ONNX 足以在 200ms 内单二进制跑通**：涂黑会撕碎上下文导致云端草稿失真；用 `[PARTY_A]`/`[AMOUNT_1]` 替换并在本地回填才能兼顾隐私与回复质量（[r/legaltech](https://www.reddit.com/r/legaltech/comments/1ralwoe/how_are_you_redacting_sensitive_info_before/)）。Rust + `ort` 运行 INT8 量化 GLiNER2（280M）在纯 CPU 上 p50 延迟仅 **~180ms**（[Rust Forum](https://users.rust-lang.org/t/building-a-production-multilingual-pii-detection-system-in-rust-with-gliner2/139964)），参照 `pii-gui` 做到规则默认内置 + ONNX 模型按需下载（[pii-gui](https://github.com/sophia486/pii-gui)），即可把“脱敏预览 + 单次批准”压进 1 步。
2. **1 步零阻尼回复的最优解不是“跨应用抢焦点浮窗”，而是“后台静默同步 + 本地单屏批准直写草稿箱”**：在 macOS 27.3 权限红标与 Tauri `NSPanel`/Wayland 断点夹击下，Raycast 式“跨应用读屏 + 模拟粘贴”已成为 2026 年的脆弱负资产；反过来，后台用 `history.list`/IMAP 静默预拉取、本地脱敏生成草稿、用户在单屏高亮预览后 1 键批准落库到远端草稿箱（协议层彻底不接 `send` 能力），既 **0 辅助权限、0 焦点劫持**，又在物理层锁死 Soul「只起草不发送」红线。
