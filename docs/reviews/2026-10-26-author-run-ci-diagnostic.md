# 作者运行入口与 P2：CI 只读诊断及 PR 草稿

核对日期：2026-10-26。仓库：`Xhhemoing/Soul`。本地候选：`5b53f195801164abec08f8eebe43b37d0a354016 + dirty`，分支 `codex/soul-review-20261024`。这是一份本地回执，没有创建 PR、推送、重跑或更改 Actions。

## CI 结论与证据

当前阻断发生在创建 job 之前：仓库级 Actions 的只读 API 返回 `enabled=false`。workflow 自身 `active` 不会覆盖仓库级禁用。因此当前没有可定位为某个失败 step 的 run，不能声称 hosted CI 通过或某个 step 已失败。

| 只读查询（均 exit 0） | 实际返回 | 结论 |
| --- | --- | --- |
| GitHub connector：按分支搜索 | 分支存在 | 不是本地独有的分支名 |
| `gh api repos/Xhhemoing/Soul/branches/codex%2Fsoul-review-20261024` | 远端 SHA `f724876591b15d1cfbb3d17be00592095e8aadf6`，protected=false | 本地三个 P0 提交与 dirty 候选不在远端 |
| `gh api repos/Xhhemoing/Soul/actions/workflows/ci.yml` | id=341161896，path=`.github/workflows/ci.yml`，state=active | 仅证明 workflow 定义启用 |
| `gh api repos/Xhhemoing/Soul/actions/permissions` | enabled=false，allowed_actions=null | 仓库级 Actions 禁用；本轮没有修改 |
| workflow runs：branch=`codex/soul-review-20261024` | total_count=0 | 该 workflow 没有本分支 run |
| repository runs：head_sha=`5b53f195801164abec08f8eebe43b37d0a354016` | total_count=0 | 没有本地 HEAD 的 Actions run |
| connector 的同 SHA PR-triggered runs | 空 | 该接口仅覆盖 PR 触发，故另用只读 Actions API 补查 push |

本地及已核实远端 SHA 的 `ci.yml` 都配置 `pull_request` 与 `push.branches=[main,codex/**]`。当前分支名匹配 push 过滤；未来若作者另行授权启用 Actions 并推送，才具备实际调度条件。不能把匹配规则当作已经触发。没有当前候选 run 链接可提供。

## 本地检查与预计执行位置

| CI 对应内容 | 本轮证据 | 界限 |
| --- | --- | --- |
| 两个 workspace 的 Rust 格式检查 | 两条 `cargo fmt ... -- --check`，exit 0 | 只检查格式 |
| root 严格 Clippy | `cargo clippy --workspace --all-targets --locked -- -D warnings`，exit 0 | 包含 P2a 的原 dead_code 修复，不等于桌面 workspace |
| 桌面严格 Clippy | 未执行 | 不能预测通过 |
| schema/source audits、dependency policy | 未执行 | 不用历史证据代签 |
| root/desktop 完整测试 | 未执行 | 本轮只有相关合成测试；CI 仍配置排除三项真实采集测试 |
| 前端 typecheck/lint | `pnpm --filter @soul/desktop lint`，exit 0 | 不代表 native IPC 或 UI 布局验收 |
| 前端定向 Vitest | `Draft.test.tsx` 16/16，exit 0 | 完整前端测试未执行 |
| HTTP lab Node 回归及 strict TypeScript | 53/53 与脚本 strict tsc 均 exit 0 | 此套脚本目前不在该 workflow 的命令里 |
| EXP-005 离线比较 | scorer 7/7、52 case 正式运行 exit 0；新增 example 后重跑 root Clippy exit 0 | 只含合成计数，不是生产匿名化或回复效果 |
| Windows Tauri 编译 | 未执行 | 不声称可打包或发布 |

原先可复现的源码失败点是 `Strict Clippy in both workspaces` 的 root 子命令：probe 引入的 `MOCK_REPLY` 与 `Case.reference` 未使用，原命令 exit 1。P2a 修复后该点在本地已退出 0。当前最先阻断仍是仓库级 Actions 禁用；若以后解除，后续实际失败位置必须由那次 run 判定，不能从局部通过推测整个工作流绿色。

## PR 描述草稿（按仓库模板，仅本地）

建议标题：`fix: stop author sessions on upstream 401 and clarify previews`

### 改动与原因

作者 B 组在上游返回 401 后，原先可能通过切换样本或修改条件再次准备并调用。现在在清理操作前读取既有固定拒绝并锁定整个会话；取消、丢弃和来源失效后的迟到 401 也保留诊断，但仍无草稿。诊断未知停止且不重试，已知 401 遇结算未知时保留复合分类。作者入口只输出固定错误与元数据，不输出正文或 key。

专用 lab host 的 API key 只驻内存，不随普通设置保存；桌面原有保存入口不变。probe 普通构建只依赖八条纯输入，gold/mock 模块收窄为测试使用；另一个 replay 示例的普通行为保留。桌面和 B 页统一“本次已脱敏用户材料预览”及未知标识风险提示，批准协议不变。

P2d 另交付了[EXP-005 合成比较](../../research/experiments/EXP-005-identifier-discovery/card.md)：输入/gold 分离，三种方法均复用生产扫描，现有、规范化、上下文候选分别严格匹配 10/36、15/36、32/36，负例误报分别 3/16、3/16、7/16。候选提高带线索目标覆盖，同时增加歧义误报；只保留离线研究，不接生产，不新增 NER、模型或依赖。独立只读评审未发现限定实验内具体缺陷。

### 验证与未执行项

候选为上述 HEAD 加 dirty，涉及 `soul-api`、`soul-runtime`、`soulcore` 的 lab 配置/运行诊断/示例，作者脚本和 B viewer、桌面预览文案，以及独立的 policy 实验 example、合成 fixtures 与研究记录。P1 独立只读评审的三项发现已修复；P2a/P2b 定向独立复核无具体缺陷。验证及失败记录见[计划 §19](../plans/2026-10-25-project-reset-plan.md#19-真实生成优先d1232026-10-26)。

真实 runtime 迟到 401 反例先 3 项失败，修后 local_workbench 11/11；Node 定向 35/35、整套 HTTP lab 53/53；两个示例 16/16 与 4/4；预览 Vitest 16/16；相关构建、格式、root workspace Clippy 和前端 lint 均 exit 0。两个作者 fake 入口 exit 0，仅为入口及结算验证。真实模型、真实库、作者评分、完整测试、桌面 Rust 和 Tauri 包未执行。hosted CI 没有当前候选 run，且仓库级禁用，不能填写通过。

### 迁移与回滚

没有 schema 或已有数据迁移，没有 CK 销毁操作。lab key 的内存状态不恢复到下一次启动。若回滚本次修复，必须保留“不落盘 key”和“401 后不得再次派发”的边界，不能将恢复原缺陷当作可接受回滚；文案和离线示例调整可独立评估回退。

### 隐私与授权

全部开发验证使用合成 fixtures、临时库和 loopback/mock 服务；未调用真实模型端点、未读取真实库或真实凭据。没有改变指定 origin、生产 redactor、单次许可、operation owner、取消后的无草稿行为或 CK 遗忘。没有推送、创建 PR、修改 Actions 设置、安装依赖或勾选人工验收清单。

## 本地分线保存补记

上述 `5b53f19 + dirty` 是诊断时的候选快照，保留其查询语义；后续 P1/P2 已按作者入口安全、probe、预览、EXP-005、文档五条工作线本地保存，最终 SHA 见本次会话回执，未推送。作者入口现支持 Windows PowerShell 5.1；提交前端点配置 10+2、runtime 11、两个示例 16+4、EXP-005 scorer 7、HTTP lab 53、Draft 16、指定 soulcore Clippy 与前端 lint 均 exit 0。仅跑已有定向检查，没有新的 hosted run 或完整 CI 结论。
