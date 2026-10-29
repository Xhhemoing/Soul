# denylist 的 score 命中诊断（P-4）

2026-10-29，起点 `2adb82c`。诊断当时的源码审计读取 94 个词、扫描 207 个 Rust 文件，实际命中 **16 处**，退出码 **1**。后续用户授权改名已实施并清零，见文末执行回执。所有命中均在 `crates/soul-policy/examples/identifier_discovery_compare.rs`。初期诊断切片未修改规则、源码、检查器或例外；修前失败证据继续保留，当前结果见文末。

## 规则与实际含义

`docs/DECISIONS.md` D22 禁止给人格方向轴量表分数；`fixtures/denylist/diagnostic_terms.txt` 将 `score` 列为禁词。`crates/xtask/src/denylist.rs` 实际遍历非豁免 `crates/**/*.rs`，包括 `examples/`，也包括例子源文件中的 `#[cfg(test)]` 模块；不是只扫描 `src/`。`score_positive` 会按下划线拆词命中，属于检查器既定行为。

该例子的输入和 gold 均由 `include_str!` 固定为 `fixtures/synthetic-identifiers/` 合成夹具。`score_positive` 判断脱敏输出是否精确匹配且不是仅归一化变化；`score_negative` 判断负例是否被更改；`score` 聚合命中与误改计数。这里的布尔结果与计数不评价人格或精神状态。从 D22 的产品语义看未见人格量表违规；从当前词法规则看，16 处仍全部违规，不能自动豁免。

## 逐条位置与可选处理

下表所有行均在上述同一文件，行号对应本轮候选。建议改名分别为 `matches_positive_redaction`、`changes_negative_input`、`evaluate_outputs`，需作者另行决定和授权实施；本报告没有执行改名。

| 行 | 标识符 | 本处作用 | 规则本意判断 | 最小处理建议 |
| ---: | --- | --- | --- | --- |
| 238 | `score_positive` | 精确脱敏布尔函数定义 | 非人格量表；词法命中有效 | 改名并同步调用 |
| 244 | `score_negative` | 负例误改布尔函数定义 | 同上 | 改名并同步调用 |
| 300 | `score` | 合成报告聚合函数定义 | 同上 | 改名并同步调用 |
| 354 | `score_positive` | 正例聚合调用 | 同上 | 随函数统一改名 |
| 355 | `score_negative` | 负例聚合调用 | 同上 | 随函数统一改名 |
| 454 | `score` | `run` 构造输出报告 | 同上 | 随函数统一改名 |
| 471 | `score_positive` | 测试：仅归一化不能算成功 | 同上；位于源文件内测试模块 | 随函数统一改名，保留断言 |
| 476 | `score_positive` | 测试：归一化后相同也不算成功 | 同上 | 同上 |
| 487 | `score_positive` | 测试：部分占位拒绝 | 同上 | 同上 |
| 492 | `score_positive` | 测试：删除整句拒绝 | 同上 | 同上 |
| 493 | `score_positive` | 测试：精确占位成功 | 同上 | 同上 |
| 494 | `score_positive` | 测试：仅剩占位符、删除上下文应拒绝 | 同上 | 同上 |
| 499 | `score_negative` | 测试：负例归一化不算误改 | 同上 | 同上 |
| 500 | `score_negative` | 测试：负例内容变更算误改 | 同上 | 同上 |
| 515 | `score` | 测试：缺少方法输出拒绝 | 同上 | 随函数统一改名，保留分母断言 |
| 529 | `score` | 测试：生成报告后检查不覆盖和输出字段 | 同上 | 随函数统一改名，保留文件断言 |

## 作者决定与影响

首选是只改三个私有函数及其调用名，不改变实验算法、序列化字段或审计覆盖。另起实现项，运行该 example 的测试及原审计，再确认这 16 处消失且无新增命中。此处是处理建议，不是已授权的生产修改。

也可选择逐文件例外，但会使整个实验示例将来的其他禁词失去检查：必须列明只允许合成脱敏评测、禁止人格量表或真实数据模式，并在示例引入真实输入/产品入口或词名已改时撤销；若只按文件豁免，范围比这三个函数更宽。不能据此扩大整个 crate 的豁免。第三个选项是维持失败，代价是相关根合成检查及审计继续非绿。作者未决定前保持第三个选项的当前状态。

## 实际命令与证据

```powershell
$ErrorActionPreference = 'Stop'
cargo run --offline --locked -q -p xtask -- denylist-audit
$auditExit = $LASTEXITCODE
Write-Output "denylist-audit exit=$auditExit"
```

当前源码命令 stdout/stderr/退出码分别保存在 `E:/Project/Soul-longrun-logs/20261029-continuation/p4-current-source.stdout.log`、`p4-current-source.stderr.log`、`p4-current-source.exit.txt`。另一次已有二进制检查得到同样 16 处；以当前源码命令的结果作为本报告主要证据。未执行该合成实验入口，未读取真实批次或更改审计规则。

## 后续执行回执（2026-10-29）

用户随后明确授权 #13，不再等待处理选择。`c3880ed` 将三个私有函数依次改名为 `matches_positive_redaction`、`changes_negative_input`、`evaluate_outputs`，同步全部13个调用点，仅增加必要的rustfmt换行；算法、序列化输出字段、夹具与断言不变。

主线程实际运行该example的7项测试通过，严格Clippy与格式检查通过；原denylist命令得到 **94词 / 207文件 / clean / exit0**，原16处消失且没有新命中。E0后续独立修复也通过，未修改任何审计规则或allowlist。原诊断失败作为修前证据保留，不再是当前候选状态。

证据位于 `E:/Project/Soul-longrun-logs/20261029-fixes/` 的 `rename-before-tests.*`、`rename-green-tests.*`、`rename-before-audit.*`、`rename-green-audit.*`、`denylist-final.*`、`memory-rename-clippy.*`、`memory-rename-r1-fmt.*`。本轮已独立只读评审，无剩余具体阻塞；未运行真实数据或端点。