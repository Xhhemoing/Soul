# Soul 架构

2026-10-25 按 D116 重写。旧版（W1–W5、U1–U7 说明与 10-15 固定基线图）见[归档](archive/ARCHITECTURE_20261025_before_reset.md)；本地 API 细节见 [architecture/local-api.md](architecture/local-api.md)。

## 1. 总体形态

```
┌──────────── 客户端 ────────────┐      ┌──────────────────────── Soul Core（本机进程） ────────────────────────┐
│ 桌面 UI（React，apps/desktop） │ IPC  │ soul-runtime：唯一持有 Session，统一命令与事件                        │
│ 未来：手机 / 网页 / 外部 agent │ HTTP │ soul-api：本机 HTTP（中期扩展为 Soul Hub，加 TLS 与设备配对）         │
└────────────────────────────────┘ ───► │ soulcore：组装各领域服务（目标：只做生命周期与依赖注入）              │
                                        │ 领域服务 → 数据主链（见第 2 节） → 底座：store / policy / egress      │
                                        └───────────────────────────────────────────────────────────────────────┘
```

客户端只通过 runtime 的命令与事件访问核心；授权、事务和遗忘只在核心判定。中期把 IPC 换成 HTTP 时 UI 不重写。

## 2. 数据主链

| 环节 | 职责 | 现在 | 目标模块 |
| --- | --- | --- | --- |
| 接入 Connector | 发现来源、增量读取、输出规范化事件与来源自然键 | JSONL、Telegram 全量导出（`soul-import`）；QQ 在 `scripts/qq-readonly/` 外部链路；前台应用时长（`soul-collect`） | `soul-connect` 接口 + 各来源实现；QQ 首版 sidecar 输出 JSONL（D117） |
| 存储 Store | 加密持久化、CK 封存、遗忘、审计 | **成熟**：SQLCipher + DPAPI → KEK → DEK → CK，约 35 张表（`soul-store`） | 保留；功能表逐步下沉到领域模块 |
| 处理 Jobs | 分段、人物合并、统计、嵌入、事实/承诺/偏好抽取 | 只有确定性计数与规则（T4D 档位、A2 摘要、问卷特质轴） | `soul-process`：后台任务框架 + 各处理任务 |
| 索引 Index | 全文与向量检索，随遗忘删除 | 无 | `soul-index`：SQLCipher 内 FTS5 + 向量表 |
| 选取 Context | 按任务组装带来源的材料包与预算 | 用户粘贴对话 + ≤32 条手选记忆内关键词匹配（`soul-memory/selection`） | `soul-context`：混合检索 + 任务预算；吸收选材实验结论 |
| 模型 Model | 生成与本地推理 | OpenAI 兼容端点（E1 链）或模板 | `soul-model`：远端 API / 本地模型 / 模板三种后端（D121） |
| 能力 Capabilities | 回复、人物分析、记忆回顾、建议、提醒 | 起草（`soul-draft`）、人脉（`soul-graph`）、档案（`soul-profile`）；提醒/事项/通知长在 soulcore 内 | 每个场景一个服务；提醒类拆为 `soul-assist` |

## 3. 现有 crate 与分层

根 workspace（`crates/`），自下而上；行数为 src 近似值（2026-10-25）。

| 层 | crate | 职责 | 状态 |
| --- | --- | --- | --- |
| L0 | `soul-schema` 1.0k、`soul-types` 0.6k | 数据契约 / 边界 DTO | 两者都放边界类型，待收敛 |
| L0 | `soul-win-dpapi` 0.3k、`soul-local-files` 0.4k | DPAPI 包装 / 原子写文件 | 稳定 |
| L0 | `soul-algo-tie` 2.7k、`soul-algo-trait` 2.6k | 冻结算法 T4D / A0–A3 | 生产只用 T4D 与 A2 |
| L1 | `soul-store-api` 2.1k | 存储接口 + 内存替身 | 稳定 |
| L2 | `soul-store` 9.8k | SQLCipher 实现 | 成熟 |
| L2 | `soul-policy` 2.9k | 出网许可、脱敏、批准、注入防护 | 成熟，安全热点 |
| L3 | `soul-egress` 0.4k | 唯一 HTTP 客户端 | 稳定 |
| L3 | `soul-import` 3.3k、`soul-collect` 1.3k、`soul-fileplan` 2.0k | 导入 / 采集 / 只读文件计划 | 接入面窄 |
| L3 | `soul-graph` 1.9k、`soul-memory` 1.5k | 人脉图 / 记忆 | 可用 |
| L4 | `soul-profile` 1.8k、`soul-draft` 2.4k | 档案语气 / 起草与人物摘要 | 可用 |
| L5 | `soulcore` 17.1k | 编排 | **热点**：`session.rs` 2.6k 行吸入 14 个 `session_*.rs` |
| L6 | `soul-runtime` 1.1k、`soul-api` 1.3k | 共享运行时 / 本机 HTTP | typed 与 `legacy_*` 并存，待收尾 |
| 工具 | `soul-testkit`、`xtask` | 测试替身 / 守卫检查 | — |

桌面 `apps/desktop/src-tauri` 是独立 Cargo workspace（约 4.6k 行），依赖 soulcore、runtime、types、api。

## 4. 重构方向（按阶段执行，不一次性重建）

1. **Session 拆薄**：业务方法迁回领域服务，`Session` 只持有 store、配置、密钥与后台工作槽；先拆提醒/事项/通知为 `soul-assist`。
2. **runtime 收尾**：删除 `legacy_*` 读接口，UI 与 HTTP 走同一套 typed 命令。
3. **研究代码移出产品测试**：`soulcore/tests` 下约 14k 行探针与 val01 评测迁入 `research/harness`，产品测试只保留回归。
4. **新模块按主链需要逐个加入**：先 `soul-index`（阶段 1），再 `soul-process`、`soul-context`、`soul-model`（阶段 2）。

## 5. 工作线与所有权

| 线 | 拥有的路径 | 依赖 |
| --- | --- | --- |
| A 界面 | `apps/desktop/src/**`（`core.ts` 命令表除外） | D 线发布的命令/事件 |
| B 接入 | `soul-connect*`、`soul-import`、`soul-collect`、`scripts/qq-readonly/` | 规范化事件 schema |
| C 理解 | `soul-process`、`soul-index`、`soul-context`、`soul-memory`、`soul-model` | store、model 接口 |
| D 核心/服务 | `soulcore`、`soul-runtime`、`soul-api`、`soul-types`、`src-tauri`、`apps/desktop/src/core.ts` | 各领域服务接口 |
| S 安全底座 | `soul-store`、`soul-policy`、`soul-egress`、`soul-win-dpapi` | 改动必须独立评审 |
| R 研究 | `research/**` | 各线公开接口，只读 |

热点文件（`session.rs`、`core.ts`、`fakeCore.ts`、`ipc_roundtrip.rs`）只归 D 线；其他线需要新命令时提交接口约定，由 D 线落地。

## 6. 不变的安全边界

只起草不发送；出网仅指定 origin、脱敏、单次批准；第三人数据默认不出本机；遗忘销毁内容密钥（CK）且索引同步删除；审计不含正文；推断带可解引用证据，用户纠正优先。详见 [SECURITY](SECURITY.md)。
