# Soul 架构

2026-10-25 按 D116 重写，并吸收同日 A/B 参考方案修订。旧版（W1–W5、U1–U7 说明与 10-15 固定基线图）见[归档](archive/ARCHITECTURE_20261025_before_reset.md)；本地 API 细节见 [architecture/local-api.md](architecture/local-api.md)；阶段框架见[重整计划](plans/2026-10-25-project-reset-plan.md)，当前执行顺序见[长时间开发计划](plans/2026-10-28-long-run-development-plan.md)，评测设计见[三线计划](plans/2026-10-27-auto-replay-eval-plan.md)。

## 1. 总体形态

```
┌──────────── 客户端 ────────────┐      ┌──────────────────────── Soul Core（本机进程） ────────────────────────┐
│ 桌面 UI（React，apps/desktop） │ IPC  │ soul-runtime：唯一持有 Session，统一命令与事件                        │
│ 本地 API / 脚本 / 外部 agent   │ HTTP │ soul-api：本机 HTTP（中期服务中心沿用同一入口）                       │
│ 中期：其他设备客户端           │      │ soulcore：组装各领域服务                                              │
└────────────────────────────────┘ ───► │ 领域服务 → 信息主链（见第 2 节） → 底座：store / policy / egress      │
                                        └───────────────────────────────────────────────────────────────────────┘
```

客户端只通过 runtime 的命令与事件访问核心；授权、事务和遗忘只在核心判定。

**数据权威**：近期本机是主数据与任务状态的权威；中期服务中心为每个数据域指定写入协调者；后期云端只持有按用途选定的独立副本，结果作为带来源的候选回到本地。远程模型调用、跨设备同步、云研究副本三种出本机操作分别授权。

## 2. 信息主链

**接入 → 规范化 → 本地存储 → 分析与确认 → 检索选材 → 任务辅助 → 纠正与遗忘**

| 环节 | 职责 | 现在承载的模块与状态 | 主要缺口 |
| --- | --- | --- | --- |
| 接入与规范化 | 来源、归属、发生时间、重复与冲突 | `soul-import`：JSONL、Telegram 全量导出，来源自然键去重；`soul-collect`：前台应用时长；QQ 只在 `scripts/qq-readonly/` 外部链路 | QQ 进入产品（D117：sidecar 输出 JSONL）；缺失与不可解码内容的分类展示 |
| 本地存储 | 原始来源、明确记忆、纠正、派生信息的保存、关联与失效 | `soul-store`：SQLCipher + DPAPI → KEK → DEK → CK，约 35 张表；遗忘即销毁 CK | 设计完整；恢复、故障、迁移与真实数据链路仍要看对应证据 |
| 分析与确认 | 区分原文观察、本人确认、统计推断、模型建议 | `soul-graph`（T4D 档位）、`soul-draft` 的 A2 摘要、`soul-profile`（问卷与纠正得到的特质轴） | 只有计数与规则；无分段、抽取 |
| 检索选材 | 当前问题需要什么、为什么选中 | `soul-memory/selection`：≤32 条显式候选内简单匹配；起草依赖粘贴对话；`soul-index`：已接资料库的内存 BM25 关键词查找 | 有界查找已接线；自动选材与语义检索仍由使用证据决定 |
| 任务辅助 | 准备、批准、执行、取消、结果结算 | `soul-draft` + `soulcore` 起草链（E1 单次批准、脱敏、预览） | 桌面与脚本共用的完整任务链（见 [S1 API 计划](plans/2026-10-25-s1-api-implementation.md)） |
| 纠正与遗忘 | 纠正优先、遗忘传播到派生对象 | `soul-store/forget`、Memory 纠正、D109 偏好 | 新增派生对象（如索引）须同步移除 |

### 存储对象的语义区别

至少区分：**原始来源、规范化事件、本人确认的信息、机器推断、可重建索引、临时任务材料**。模型输出须经本人确认才成为长期事实；录入时间不能充当事实的有效时间。

`soul-index` 只在内存中：库里每段正文都以 CK 封存、遗忘靠销毁 CK，落盘的明文词项索引会在空闲页中残留；当前资料库每次查找只从仍有效的来源临时重建索引，查询后丢弃；来源失效与遗忘不会留下可复用词项缓存，`Debug` 只打印计数。

## 3. 现有 crate 与分层

根 workspace（`crates/`）共 23 个成员，自下而上。行数为 `crates/<c>/src/**/*.rs` 的非空行（HEAD `b772e2c`，2026-10-27 重算）。同层之间有依赖：`soul-import`→`soul-graph`、`soul-draft`→`soul-profile`、`soul-api`→`soul-runtime`；没有下层依赖上层。

| 层 | crate | 职责 | 状态 |
| --- | --- | --- | --- |
| L0 | `soul-schema` 1.0k、`soul-types` 0.6k | 数据契约 / 边界 DTO | 两者都放边界类型，待收敛 |
| L0 | `soul-win-dpapi` 0.3k、`soul-local-files` 0.4k | DPAPI 包装 / 研究导出的单文件发布（不覆盖已有文件） | 稳定 |
| L0 | `soul-algo-tie` 2.7k、`soul-algo-trait` 2.6k | 冻结算法 T4D / A0–A3 | 生产只用 T4D 与 A2 |
| L0 | `soul-index` 0.5k | 内存全文索引 | 已接资料库，每次查询临时重建 |
| L1 | `soul-store-api` 2.1k | 存储接口 + 内存替身 | 稳定 |
| L2 | `soul-store` 10.0k | SQLCipher 实现 | 设计完整 |
| L2 | `soul-policy` 2.9k | 出网许可、脱敏、批准、注入防护 | 安全热点 |
| L3 | `soul-egress` 0.6k | 唯一 HTTP 客户端 | 安全底座 |
| L3 | `soul-import` 3.3k、`soul-collect` 1.3k、`soul-fileplan` 2.0k | 导入 / 采集 / 只读文件计划 | 接入面窄 |
| L3 | `soul-graph` 1.9k、`soul-memory` 1.5k | 人脉图 / 记忆 | 可用 |
| L4 | `soul-profile` 1.8k、`soul-draft` 2.8k | 档案语气 / 起草与人物摘要 | 可用；`owner_voice` 只被评测桥使用 |
| L5 | `soulcore` 18.0k | 编排 | **热点**：`session.rs` 2.7k 行，经 `#[path]` 引入 16 个 `session_*.rs` |
| L6 | `soul-runtime` 1.6k、`soul-api` 1.9k | 共享运行时 / 本机 HTTP | 主体为 typed；runtime 保留 3 个 `legacy_*` 兼容读，typed 的 `status`/`people`/`memory` 也建在它们之上（`soul-runtime/src/lib.rs:71`、`:94`、`:135`），外部调用方只有桌面 `commands.rs` |
| 工具 | `soul-testkit` 0.8k、`xtask` 1.8k | 测试替身 / 守卫检查 | — |

桌面 `apps/desktop/src-tauri` 是独立 Cargo workspace（src 非空行约 5.1k、tests 约 8.0k），依赖 soulcore、runtime、types、api。根 workspace 的 4 个测试（`soulcore/tests/assistance_runtime_driver.rs`、`notification_runtime_driver.rs`、`unified_assistance_crash.rs`、`unified_assistance_flow.rs`）经 `#[path]` 直接编译桌面的 `assistance_runtime`、`notification_runtime`、`notification_transport` 模块，改这些模块时也要跑根 workspace 的对应测试。

三线评测 harness 在 `scripts/soul-eval/`（Python），经 `crates/soulcore/examples/soul_eval_bridge.rs` 调用生产的 `soulcore::capabilities`、脱敏、单次批准与出网。本人声音回放位于 `scripts/soul-eval/voice/`，另经 `replay_eval_bridge.rs`；它的批准接线、派发前审计、姓名表脱敏和固定错误分类已在 `5cbd7bc` 补齐，真实入口须显式 `--identifiers` 表，现状见 [STATUS](STATUS.md)。生产起草默认仍是 `DRAFTING_INSTRUCTION_V2`，`DraftV3` 只被评测桥和测试引用。MCP 适配目前只在 `scripts/soul-eval/mcp_server.py`（只提议，按计划冻结），`soul-api` 没有 MCP 端点。

## 4. 演进原则

1. **职责先由现有模块承载**，不预先新建一批 crate；某个切片确有需要（如独立的隐私或依赖理由）时再拆出。
2. **不先全面拆薄 Session**；在实际触及的操作上局部解决耦合，热点文件单一写者。
3. **runtime 是共同入口**：桌面、本地 API、脚本、中期多端都经它；`legacy_*` 在触及时迁移。
4. **研究代码不阻塞产品**：`soulcore/tests` 下的探针与评测在相关研究重新启动时再迁入 `research/`，不作为开工前置。

## 5. 角色与所有权

近期两条实现线加主线程与独立评审（见[重整计划 §8](plans/2026-10-25-project-reset-plan.md#8-派工)）。

| 角色 | 拥有的路径 | 说明 |
| --- | --- | --- |
| 本地能力实现者 | `crates/**`、`apps/desktop/src-tauri/**`、`apps/desktop/src/core.ts` | 当前切片涉及的 Session/runtime、数据与共享接口；授权、事务、来源失效协议串行处理 |
| 产品体验实现者 | `apps/desktop/src/**`（`core.ts` 除外） | 工作区、列表与详情、流程与交互；消费已交接的接口 |
| 主线程 | `docs/**`、`research/**`、共享文件的调度 | 选定完整结果、协调接口、集成、构建与验收 |
| 独立评审者 | 只读 | 授权、数据正确性、生命周期、证据边界；安全底座（`soul-store`、`soul-policy`、`soul-egress`、`soul-win-dpapi`）的改动必须评审 |

热点文件（`session.rs`、共享 DTO、`core.ts`、`fakeCore.ts`、Tauri commands、`ipc_roundtrip.rs`）同一时间只有一名写者；接入脚本（`scripts/qq-readonly/`）可由空闲名额单独承担。

## 6. 不变的安全边界

只起草不发送；出网仅指定 origin、脱敏、单次批准；第三人数据默认不出本机；遗忘销毁内容密钥（CK）且派生索引同步移除；审计不含正文；推断带可解引用证据，用户纠正优先。详见 [SECURITY](SECURITY.md)。
