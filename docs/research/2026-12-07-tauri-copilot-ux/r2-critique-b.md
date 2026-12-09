<!--
- Model: 4 Carbon
-->

---

### 1. 砍掉对手稿里 3 条最水/缺证据/过度防御的论断

1. **拿“30 页长文脱敏”论证即时回复（场景跑题）**：课题锚定 `<3s` 的 1 步回复心流，对手却搬出律师在 30 页文档内手动替换 40 处人名的离线批处理痛点充数，延迟容忍度差两个数量级，靶子画歪。
2. **把“模拟粘贴”等同于“破坏不发送红线”（过度防御）**：物理剥离 `Enter` 键码的 `Cmd+V` 仅向输入框缓冲区落字，绝不触发发送；其真硬伤是系统权限摩擦而非机制越界，一刀切封死只会把重度体验退化为纯剪贴板中转。
3. **孤证泛化与静态基准误读（证据失真）**：凭社区单帖吐槽断言 Raycast“占 1.5GB、冷启 5–6s”属以偏概全；拿 [Dawloom 基准测试](https://dawloom.com/blog/tauri-vs-electron-vs-wpf-benchmark/)常驻单窗占 142MB 判 Tauri 内存死刑，无视后台不挂载 WebView 即可剥离渲染子进程开销。

### 2. 承认对手稿里真正击中我方盲区的 2 条硬事实

1. **macOS 27.3 权限硬墙废掉“默认模拟粘贴”**：[512 Pixels](https://512pixels.net/2026/11/macos-27-3-bringing-new/) 与 [DEV Community](https://dev.to/alanwest/macos-273-accessibility-warning-keeps-popping-up-dont-reset-your-permissions-55nj) 证实，27.3 拆出 `System & App Protection Override` 后，跨应用发送 `Cmd+V` 亦强制经历 9 步红标警告、逐宿主 App 授权与菜单栏常驻蓝标，直接击穿我方初稿“仅模拟粘贴即可零劝退”的假设。
2. **Tauri macOS 抢焦缺陷（[GitHub #14102](https://github.com/tauri-apps/tauri/issues/14102)）与 WebView 冷启冲突**：Tauri 标准窗在 macOS 下 `focusable: false` 失效会抢夺宿主焦点；我方同时承诺“平时销毁 WebView 保 `<25MB`”、“`<40ms` 首帧”与“100% 光标归位”，漏算了 WebView 冷重建延迟及焦点丢失对中文输入法的破坏。

### 3. 双方仍未证伪的关键事实分歧

- `[DISPUTE]` **确定性脱敏在中文非标语料上的漏检率**：双方均凭 Presidio 22.7% 精确率（[anonym.legal](https://anonym.legal/blog/false-positive-tax-pii-detection-precision-2025)）否决重型 NER，但我方“本地词典+正则自动机”对未入库简称、口语报价与临时内部代号的漏召回率，尚无真机语料实测证伪。
- `[DISPUTE]` **销毁 WebView 后按需重建能否守住 `<40ms` 首帧**：常驻 WebView2 实测 142MB，但销毁后冷唤醒落在 `<40ms` 还是 `150ms+`（即 HUD 是否必须弃用 WebView 改写系统原生面板），双方均缺实测计时。
- `[DISPUTE]` **macOS 27.3 下“0 权限手按 `Cmd+V`”与“授权自动落字”的留存拐点**：多按 1 次粘贴键的损耗 vs 9 步高危弹窗加常驻蓝标的劝退率，尚缺转化数据证伪。

### 4. 融合双方优点后的 1 条最优主线判断

锁定**“纯 Rust 无 WebView 后台同步内核（`<15MB`，`keyring` 存凭据、慢 I/O 剥离写锁，仅读显式授权源以规避 [Granola 式窃听诉讼](https://btlaw.com/en/insights/alerts/2026/what-the-granola-class-action-means-for-companies-building-and-deploying-conversation-capture-tools)）+ 原生非激活 HUD 面板（macOS `NSPanel` / Win32 `WS_EX_NOACTIVATE`，根治 WebView 内存税与焦点劫持）+ 分级落字闭环”**：唤起即原位展示琥珀色锁标假名快照（未批 0 字节出境，`Tab` 秒切锁词），首按 `↵` 整块批准流式起草，次按 `↵` 本地逆映射真值写入阅后即焚剪贴板并归还光标——**默认走 0 高危权限、顺手 `Cmd/Ctrl+V` 落字（`Cmd+Z` 原生可逆）；自动模拟粘贴降为单宿主按需授权的可选增强，物理层永久剥离发送键码。**
