# S1 HTTP合成实验台

这是调用专用本机lab HTTP API的零依赖TypeScript runner。它不直接连接模型端点、不读取日常配置、不操作QQ或真实聊天。`cases.ts`的20条是合成黄金候选，覆盖事实问答、接受、拒绝、不确定、时间边界、隐私、缺信息、纠正、注入和作者立场。它们不代表作者的真实风格，质量结论必须由作者逐条评分。

Node需支持TypeScript type stripping；已在Node24.18.0验证。无需安装依赖。所有命令在项目根目录用PowerShell运行。

## 自测与空评分表

```powershell
$ErrorActionPreference = 'Stop'
node --version
if ($LASTEXITCODE -ne 0) { throw 'node failed' }
node --experimental-strip-types --test scripts/s1-http-lab/runner.test.ts
if ($LASTEXITCODE -ne 0) { throw 'runner tests failed' }
```

评分表初始20项的`author_rating`和`author_notes`均为null。五档为“可直接用、轻改、重写、拒绝、未生成”；runner不代作者评分。

```powershell
$ErrorActionPreference = 'Stop'
node --experimental-strip-types scripts/s1-http-lab/cli.ts --scorecard-only --output 'E:\Lab\new-scorecard-directory'
if ($LASTEXITCODE -ne 0) { throw 'scorecard failed' }
```

输出目录的父目录必须已存在，输出目录必须是新目录；不会覆盖旧证据。

## 专用fake host整链

先由可信操作者启动新的隔离lab host，使用全新的绝对`--root`目录，默认fake模式。host会在该目录创建`credentials.json`，格式为`{endpoint,token}`；不要把token复制到命令行或报告。普通生产agent HTTP API不支持本实验台权限。

```powershell
$ErrorActionPreference = 'Stop'
cargo run -p soul-api --features local-validation --example draft_http_lab --locked -- --root 'E:\Lab\fresh-host-root' --serve-seconds 600
if ($LASTEXITCODE -ne 0) { throw 'lab host failed' }
```

先创建父目录，`fresh-host-root`本身必须不存在。该命令在当前终端保持运行，在另一个PowerShell终端运行下述runner。向host根目录写入UTF-8 `stop`文件可请求关闭；host会等待已派发工作物理结算。调试时可复用已经构建的`draft_http_lab`可执行文件，无需每次重新编译。

```powershell
$ErrorActionPreference = 'Stop'
node --experimental-strip-types scripts/s1-http-lab/cli.ts --credentials 'E:\Lab\fresh-host-root\credentials.json' --output 'E:\Lab\new-fake-report' --approve-synthetic-t3 --max-requests 20
if ($LASTEXITCODE -ne 0) { throw 'fake lab run failed; retain report' }
```

runner先读取profile/memories，在所有prepare前设置register/plain、directness/balanced、warmth/even、emoji_use/never，报告注明这些合成中立设置不代表作者风格。runner核对`GET /v1/lab/info`为fake、synthetic_only，再要求资料库为空。随后逐例通过lab导入合成JSONL，经生产confirm、资料库列表/全文查找/正文核对、会话时间线、明确选材、原文prepare、批准、start、状态结算、结果、discard。每次仅一个操作，无生成重试。会话引用和事件UUID取自后端，不假设输入ID就是内部ID。遇到错误停止后续例；已知正在运行的操作先尝试cancel并等待物理结算，未知状态写明停止。

没有`--approve-synthetic-t3`时只prepare占位处理；不会批准原文，也不会start。`--prepare-only`始终不start。`--max-requests`为1至20的硬start上限，达到上限的后续例仍可prepare。每次请求在发送前计数，失败不重试。

## 独立取消场景

使用另一个全新fake host root并设置足够的`--fake-delay-ms`（例如1000），避免结果在cancel前已经完成。取消场景只用第一条候选且只start一次，不算作20条质量结果。

```powershell
$ErrorActionPreference = 'Stop'
node --experimental-strip-types scripts/s1-http-lab/cli.ts --credentials 'E:\Lab\fresh-cancel-root\credentials.json' --output 'E:\Lab\new-cancel-report' --approve-synthetic-t3 --scenario cancel --max-requests 1
if ($LASTEXITCODE -ne 0) { throw 'cancel case failed; retain report' }
```

runner在cancel后继续读取operation，确认`physical_running=false`、state为cancelled且无可读结果后才discard。`--settle-timeout-ms`默认为180000；超时或不可核实状态会停止，不启动下一例。

## 真实端点与已有项目依据

2026-10-26的当前任务已要求20条合成样本真实T3；沿用[ADR-004](../../docs/decisions/ADR-004-s1-reply-development.md)既定端点`https://api.xhh.cloudns.be/v1`、主模型`gpt-6.1-sol`、低成本模型`gpt-6-luna`，不再重复要求作者复述。实际配置查明结果、鉴权阻断和运行证据见[重整计划§14](../../docs/plans/2026-10-25-project-reset-plan.md#14-p1-优先与端点依据2026-10-26)。旧研究预算不自动变成本批预算。

可信host通过`--real --origin https://api.xhh.cloudns.be --model gpt-6.1-sol --timeout-secs 120 --key-env SOUL_T3_KEY`配置，全新root规则不变。`SOUL_T3_KEY`是操作者明确指定的专用进程环境变量；host也支持`--key-stdin`，不要将key作为命令参数。runner仍只连接localhost bearer API，模型凭据交给host，不交给runner。

runner默认拒绝real host；显式`--real`才允许准备。缺少`--budget-usd`或`--accept-unknown-cost`时仍只prepare、不start。费用未知的执行必须明确选择这些参数，示例金额只是参数演示，不能冒称已由项目历史授权：

```powershell
$ErrorActionPreference = 'Stop'
# 使用当前任务适用的声明预算；该字段不会技术性限制美元费用。
node --experimental-strip-types scripts/s1-http-lab/cli.ts --credentials 'E:\Lab\fresh-real-root\credentials.json' --output 'E:\Lab\new-real-report' --real --approve-synthetic-t3 --budget-usd 1 --accept-unknown-cost --max-requests 20
if ($LASTEXITCODE -ne 0) { throw 'real lab run failed; retain report' }
```

`--budget-usd`只记录声明预算。当前API不提供usage/cost，报告中保持null，美元预算无法技术强制；只有start请求数上限可强制。必须使用有效的既定服务凭据；401时记录失败并停止，不轮流尝试其他服务的key。取消可能已经产生端点费用，也不自动重试。

## 报告边界

每次运行输出JSON、Markdown和初始作者评分表。报告包含目标、合成前文、意图、未发送给模型的验收条件、实际草稿、实际source、fallback、整例耗时、端点origin/model、operation及失败。耗时包含导入、检索、准备、生成和清理，不冒称纯模型延迟。评分初始null。

批准前`body_preview`仅记录摘要和字符数；选材不等于实际请求，实际dispatch标为unknown，端点返回单独记录。fake即使返回`source=user_endpoint`也只说明走了fake端点工程路径，不能声称真实模型质量合格。usage/cost未知不填零。没有实际生成时保存null和具体状态，不冒充20条运行成功。

Node自测中的HTTP测试服务用于验证runner契约、次数上限、取消结算与报告；它不替代Rust host实际整链或真实T3验收。
