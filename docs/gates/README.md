# docs/gates/ — 本地门禁记录

> 2026-11-06（[D130](../DECISIONS.md#2026-11-06-旧文档作废与并存冲突统一)）：下文“已有记录”、G-M 作者清单，以及 Goal 关闭条件与 AC 编号所依据的 ACCEPTANCE，都已作废并移入[作废归档](../archive/void-20261106/README.md)，只作历史证据。三道门的命令与记录模板仍可参考；发布前须先重新制定验收条件，写定前不得宣称任何版本通过发布验收。
>
> 2026-10-23：[D110 / ADR-001](../decisions/ADR-001-repository-governance.md)恢复远端合成 CI 配置，普通合并改按目标 SHA 的远端检查结果，不再套用 D63 的逐 SHA 本地门禁记录要求。
> 本目录继续保存作者控制机器上的正式平台证据；[CI 覆盖](../operations/ci.md)不替代下述 G-L/G-W/G-M 或 Goal 关闭条件。远端是否已启用、是否实际通过见 [STATUS](../STATUS.md)。

## 三道门

| 门 | 在哪跑 | 命令 | 覆盖 |
|---|---|---|---|
| **G-L** | Linux 开发机（D62：本项目指定的 Linux 门禁机，4 vCPU / 3.9 GB） | `just ci-full` | lint / schema / e0 / denylist / fixtures-verify / `cargo test --workspace --all-targets` / smoke-lint / sbom / ui-lint / ui-test / `cargo deny check` / `cargo deny list` |
| **G-W** | 作者 Win11 真机 | `pwsh -NoProfile -File scripts/gate-win.ps1` | `cargo test --workspace --all-targets`（含 SQLCipher、DPAPI）/ 桌面壳 `--all-targets` / 前端 lint、test、bundle / release 二进制 / `soul.exe` 内嵌 `asInvoker` / `install-smoke.ps1 -SkipInstall` |
| **G-M** | 作者 Win11 真机 | `scripts/author-manual-checklist.md` | `tauri build`、真装真卸、托盘、UAC、进程名、WebView2 抓包、真机采集（没有任何自动化能替） |

G-W 的 Windows TCP 观察必须记录至少 1 次成功查询且未观察到该子进程的非回环连接；监测器缺失或任一次查询报错必须失败，不能记成 skipped success。`0 sample(s)` 不是观察通过；旧脚本即使打印 green，也不能用该行补齐 AC-21。TCP 表轮询不覆盖 UDP，也不替代 G-M 的 WebView2 出网观察。

不在 G-L 里的：桌面壳 mock-runtime 测试（`just desktop-shell-test`：`ipc_roundtrip` / `command_surface` / `no_egress_path`）需要 webkit2gtk 开发库，门禁机没有也装不了（无 sudo）。G-W 的 `desktop-test --all-targets` 覆盖同一批文件；有 GUI 栈的 Linux 机器跑了也写进记录。

哪些改动必须带 G-W：`apps/desktop/**`、`crates/soul-collect/src/windows.rs`、`crates/soul-win-dpapi/**`、`installer-hooks.nsh` / `tauri.conf.json`。

## 开发反馈与正式验收

- 定向 crate、前端单文件或脚本受控测试是开发反馈，不自动获得 G-L/G-W 结论。正式门禁覆盖和人工观察沿本页及验收规范；普通合并的证据策略按 D110，项目协作分工见 [AGENTS.md](../../AGENTS.md)。
- 同时只安排一份完整构建/门禁/打包；由集成人协调，不能靠多个 agent 各自跑全套争抢同一机器。不要全局覆盖 `CARGO_TARGET_DIR`，当前 G-W 仍按固定 root/desktop target 路径读取产物。
- 传入 `-SkipWorkspaceTests` 是局部复跑；无论脚本末尾如何着色，都不能记录为完整 G-W 通过。逐项记录 SKIPPED / NOT RUN 与原因，不能沿用旧源码绿灯补齐。
- 原始日志和执行结果是证据；摘要不代替实际运行。源码、依赖或脚本变动后重新确定候选和必要验证，不用更新记录中的 SHA 代替重测。

## 命名规则

```
<yyyymmdd>-<sha7>-linux.md   # G-L
<yyyymmdd>-<sha7>-win.md     # G-W（G-M 的七条也填在同一文件的手动节）
```

sha7 是跑门禁时 `git rev-parse --short=7 HEAD`。工作区不干净就先提交，门禁记录对着的必须是一个提交。

## G-L 记录模板

```markdown
# G-L 门禁记录 — <yyyy-mm-dd> — <sha7> — linux

## 环境
| 项 | 值 |
|---|---|
| 主机 | <OS / CPU / RAM> |
| 分支 / sha | `<branch>` / `<sha7>` |
| rustc / cargo | |
| node / pnpm / just | |
| cargo-deny | |
| 运行人 | |
| 干扰 | <同机并行负载等> |

## 结果（`just ci-full` 各门）
| 门 | 命令 | 结果 | 备注 |
|---|---|---|---|
| lint | `just lint` | ✅/❌ | |
| schema | `just schema` | ✅/❌ | |
| e0 | `just e0` | ✅/❌ | |
| denylist | `just denylist` | ✅/❌ | |
| fixtures-verify | `just fixtures-verify` | ✅/❌ | |
| test | `just test` | ✅/❌ | <binaries / passed / failed / ignored> |
| smoke-lint | `just smoke-lint` | ✅/❌ | 有无 pwsh |
| sbom | `just sbom` | ✅/❌ | 组件数 |
| ui-lint | `just ui-lint` | ✅/❌ | |
| ui-test | `just ui-test` | ✅/❌ | <文件数 / 通过数> |
| deny | `just deny` | ✅/❌ | advisories / bans / licenses / sources |
| deny-list | `just deny-list` | ✅/❌ | |

**结论：** G-L 绿 / 红（红的写明哪一门、日志在哪）。

## 耗时
| 场景 | 耗时 |
|---|---|
```

## G-W 记录模板

`scripts/gate-win.ps1` 跑完会把结果表打印出来；核对实际执行范围、退出码和跳过项后记录，再补环境表与手动节。绿色文字本身不是完整验收证明：

```markdown
# G-W 门禁记录 — <yyyy-mm-dd> — <sha7> — win

## 环境
| 项 | 值 |
|---|---|
| 主机 | Windows 11 <build> / CPU / RAM |
| 分支 / sha | |
| rustc / node / pnpm | |
| WebView2 Runtime 版本 | |

## 结果（`scripts/gate-win.ps1`）
<脚本打印的表>

## 手动节（G-M，`scripts/author-manual-checklist.md`）
| 节 | 结果 | 备注 |
|---|---|---|
| 0 打包 | | |
| 1 静默装 → smoke → 卸载 | | |
| 2 托盘 | | |
| 3 不提权 | | |
| 4 进程名 | | |
| 5 云开关无流量 | | |
| 6 真机采集 | | |
| 7 环境相关 | | |
```

## 已有记录（已作废，D130；只描述各自原版本）

- [20261019-b22b7be-win.md](../archive/void-20261106/gates/20261019-b22b7be-win.md) — 严格 Clippy 整理后的干净候选完整 G-W PASS，原始证据已独立核验：根 1317、独立桌面 131、前端 668 通过，release/manifest/smoke 通过；正式关闭边界不变。
- [20261019-6f8f31f-win.md](../archive/void-20261106/gates/20261019-6f8f31f-win.md) — 干净候选完整 G-W PASS，原始证据已独立核验：根 1317、独立桌面 131、前端 668 通过，release/manifest/smoke 通过；G-L 暂缓，完整 G-M、NSIS、安装卸载和真实效用未完成。
- [20261019-2e37a6e-win.md](../archive/void-20261106/gates/20261019-2e37a6e-win.md) — 完整入口执行 FAIL：密钥修复套件 49 通过；后续草稿撤回测试的合成 HTTP 端点在 Windows 返回 WouldBlock。独立桌面及后续阶段未运行。
- [20261019-629c739-win.md](../archive/void-20261106/gates/20261019-629c739-win.md) — 完整入口执行 FAIL：根 workspace 的并发密钥读取遇 Windows os error 33；后续桌面、前端、打包与 smoke 未运行。修复后需新候选完整复跑。
- [20261019-237ef18-win.md](../archive/void-20261106/gates/20261019-237ef18-win.md) — 固定候选 `237ef18` 的完整 G-W 执行通过；不覆盖后续候选。文档 HEAD `b1147e3` 后续运行同一 release 取得部分真实桌面与原生通知回调证据。G-M 作者清单未勾选，气泡点击等仍待观察；G-L 暂缓，NSIS / 安装卸载未运行。
- [20260927-6fa479f-win.md](../archive/void-20261106/gates/20260927-6fa479f-win.md) — 2026-11-04 从旧分支补入的历史回执，原文报告 6fa479f 当时完整 G-W exit 0；本次只整合文档，未重新读取仓外日志或验证产物，不覆盖当前候选。
- [20260925-ebff0c9-win.md](../archive/void-20261106/gates/20260925-ebff0c9-win.md) — NOT VERIFIED：原始 worktree、target 与外部 NSIS 证据目录已缺失，历史 PASS / 测试数量不能复核或移用。真实安装/卸载跳过，G-L / G-M 未齐。

- [20260925-95ff7d6-win.md](../archive/void-20261106/gates/20260925-95ff7d6-win.md) — 安装修复的隔离 G-W 与独立受控回归通过；首次真实安装失败、恢复有残留，真实 NSIS 副本验证被执行审核阻断。G-M 未完成、G-L 暂缓。

- [20260924-e2fdf16-win.md](../archive/void-20261106/gates/20260924-e2fdf16-win.md) — 该历史固定源码的 G-W、NSIS / 打包后 smoke 通过；后续安装与修复状态见 9 月 25 日记录。

- `20260904-6f6a259-linux.md` — G-L 绿（含 deny-list）；无 G-W

| 文件 | sha | 门 | 结果 |
|---|---|---|---|
| [20260903-e2b4e48-linux.md](../archive/void-20261106/gates/20260903-e2b4e48-linux.md) | e2b4e48 | G-L | 11/11 绿（`deny-list` 当时尚未入 `ci-full`；ui-test 全量并发下 1/161 偶发超时，单文件重跑过） |
