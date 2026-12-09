# Soul 调研与实验单一索引（docs/RESEARCH_INDEX.md）

> **开工前置铁律**：发起任何论文/算法/架构调研前，先检索本表、[`research/README.md`](../research/README.md) 与全局 `~/.agents/knowledge/INDEX.md`；新调研必须落盘并同轮追加 1 行摘要，禁止重复立项调研。

| 日期 | 主题 | 核心硬结论（≤3 句） | 失效 / 复核条件 | 报告路径 |
|---|---|---|---|---|
| 2026-11-06 | 当前状态与阶段优先级 | 以 `docs/STATUS.md`（≤40 行）作为唯一当前进度入口，避免跨 8 份历史规划文档反复全量读取。 | 每次交付同步更新 `STATUS.md` | [STATUS.md](STATUS.md) |
| 2026-11-05 | 实验卡与调研留存体系 | 全部实验、评测与外部资料结论按实验卡规范沉淀于 `research/`，原始日志留仓库外由卡片引用。 | 实验基线迭代时追加条目 | [research/README.md](../research/README.md) |
| 2026-12-05 | `F04c 复燃一响` 悖论公理化证明与零参数候选状态机（GPT-6.3 Wave 2） | 1) 严格证明「UTC 自然日口径 + 任意秒平移不变」字面互斥（须采用整日平移），且 `COPY_ZH.md` 原无条件回强句与防瞬时复燃互斥；2) 构造复用既有常量 `3` 自然日、0 新增自由参数的断档恢复状态机（360 天断档后 1 日一来一回先判中等、满 3 个直连自然日恢复强，6/6 Rust 测试通过）；3) 严守 `DECISION.md` 冻结纪律，保留为候选方案待作者拍板，未覆盖 `T4D`。 | 作者拍板启用 F04c 候选改判并开放 `COPY_ZH.md` 修订时接入 | [tie.rs](C:/Users/86080/.t3/scratch/2026-12-05-gpt-6-3-25f0ab39/gpt-6.3-wave2-solutions/wave2/05-soul/tie.rs) |
| 2026-12-08 | `Soul` Wave 2 桌面端未提交改动双核源码与 UX 深度审计（Carbon × Neon 双盲互审） | ① 揪出高频起草流 3 大断点：`≤1250px` 窄窗下粘贴框随左栏 `display:none` 消失、快捷语气胶囊点选触发 `memoryEdit()` 清空已生成草稿与上下文、缺 `Cmd+Enter`/`Esc` 键盘闭环；② 查出 4 处代码级 P0/P1：`DraftConversation.tsx:264,381` UTF-32 字数校验误将全局 `draftLane` 永久锁死、`draftPaste.ts` 敏感原文跨分支驻留内存、`core.ts` 10+ 写命令漏 `correlationId` 回声自杀与 `window.focus` 切窗误清纯粘贴草稿、`App.tsx` 永不刷新 `configSnapshot()`；③ 定位暗色 `--accent`/`--warn` 撞色、亮色主色仅 4.06:1/3.57:1 未过 AA、窄窗抽屉无遮罩点击穿透，给出 Top 6 最小外科修复方案。 | 完成 Top 6 修复并通过 `pnpm test` + `pnpm lint` 后复核 | [2026-12-08-wave2-ux-code-deep-audit.md](research/2026-12-08-wave2-ux-code-deep-audit.md) |
