# S1 HTTP合成实验台

这是调用专用本机lab HTTP API的零依赖TypeScript runner。它不直接连接模型端点、不读取日常配置、不操作QQ或真实聊天。`cases.ts`的20条是合成黄金候选，覆盖事实问答、接受、拒绝、不确定、时间边界、隐私、缺信息、纠正、注入和作者立场。它们不代表作者的真实风格，质量结论必须由作者逐条评分。

Node需支持TypeScript type stripping；已在Node24.18.0验证。无需安装依赖。所有命令在项目根目录用PowerShell运行。

## 自测与空评分表

```powershell
$ErrorActionPreference = 'Stop'
node --version
if ($LASTEXITCODE -ne 0) { throw 'node failed' }
node --experimental-strip-types --test "scripts/s1-http-lab/tests/*.test.ts"
if ($LASTEXITCODE -ne 0) { throw 'lab tests failed' }
```

五个原有测试文件位于 `tests/`，保留原有 53 项测试。作者入口的新增测试也在该目录，只把 PowerShell 源码作 AST 解析，执行凭据读取前的纯参数检查与纯 URI 校验；不会执行完整作者入口或读取真实来源。自测需本机 `pwsh`，不在 PATH 时可用 `SOUL_TEST_PWSH` 指向其绝对路径。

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

`--budget-usd`只记录声明预算。当前API透传端点报告的prompt/completion/cached tokens；缺项保持null。没有计价来源时cost仍为null，美元预算无法技术强制；只有start请求数上限可强制。必须使用有效的既定服务凭据；401时记录失败并停止，不轮流尝试其他服务的key。取消可能已经产生端点费用，也不自动重试。

## 报告边界

每次运行输出JSON、Markdown和初始作者评分表。报告包含目标、合成前文、意图、未发送给模型的验收条件、实际草稿、实际source、fallback、整例耗时、端点origin/model、operation及失败。耗时包含导入、检索、准备、生成和清理，不冒称纯模型延迟。评分初始null。

批准前`body_preview`仅记录摘要和字符数；选材不等于实际请求，实际dispatch标为unknown，端点返回单独记录。fake即使返回`source=user_endpoint`也只说明走了fake端点工程路径，不能声称真实模型质量合格。usage缺项与cost未知均不填零。没有实际生成时保存null和具体状态，不冒充20条运行成功。

Node自测中的HTTP测试服务用于验证runner契约、次数上限、取消结算与报告；它不替代Rust host实际整链或真实T3验收。

## A组：reported usage与网关说明

原20条合成黄金候选标记为 `A_group=synthetic`，与host的`run_mode=real/fake`分开。端点响应中的`usage.prompt_tokens`、`usage.completion_tokens`和`usage.prompt_tokens_details.cached_tokens`由生产解析器提取，经原Session唯一结果槽回读，HTTP wrapper单独投影，不改变旧Draft JSON，不缓存原始响应。每个计数只接受非负安全整数，缺测、异常、超限分别保持null；明确报告的零保留为零。

报告逐条列出三项，并按实际尝试start的请求汇总known/unknown覆盖。prompt已经包含cached部分，总计仅加prompt与completion；部分和明确标为已知部分，不从token数推测费用。

> 网关存在约4.2k token隐藏前置提示（作者提供的网关说明，非本机完整可见请求；不从reported usage扣4200，不视为每次实测）。

作者更换本机凭据后，使用同一真实host与runner命令重跑20条A组，仍只使用合成材料。当前服务已由作者确认可用，不对旧401无变更重试，也不重复索取既定端点和模型。A组结果用于工程和合成基线，不替代B组作者评分。

## B组：QQ式本地回复评阅

B自动载入20条历史待回样本，不再要求作者先挑数据。左侧切换样本，中间按聊天顺序显示：群友在左、本人在右，同一群友跨样本使用固定匿名编号；右侧展示模型草稿和五档评分。本人历史实际回复仅在独立折叠区作本地对照，不混进模型草稿或提示。群聊时间相邻不证明回复对象，本人相邻消息也可能回复其他人，界面保留这个不确定性。

来源仅为当前任务授权的独立测试库；不读取日常库或QQ在线库。Rust `b_group_candidates` 的标准输出只能直接进入Node viewer内存，禁止重定向真实正文文件或贴入聊天。Windows只读入口要求既有DB/WAL/SHM与无活跃写者，保护句柄禁止写入和删除；不迁移、恢复、checkpoint或创建密钥，其他平台明确拒绝。已知标识使用生产redactor；未知自由文标识可能残留，作者可在实际外发预览前添加隐藏词。

正式入口负责先启动并核对专用AuthorReview host，再读候选并连接现有聊天页；host不可达或配置不符时不发布回复评阅URL。先以合成数据运行完整接线：

```powershell
$ErrorActionPreference = 'Stop'
$reviewRun = Join-Path $env:LOCALAPPDATA ('SoulReview-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $reviewRun | Out-Null
node --experimental-strip-types scripts/s1-http-lab/b-review-start.ts --fake --synthetic --host-executable 'E:\Lab\bin\draft_http_lab.exe' --host-root (Join-Path $reviewRun 'host') --source-executable 'E:\Lab\bin\b_group_candidates.exe' --metadata (Join-Path $reviewRun 'control.json') --receipt (Join-Path $reviewRun 'ratings.json')
if ($LASTEXITCODE -ne 0) { throw 'B review failed' }
```

启动器要求明确选择`--fake`、`--real`或`--browse-only`。host-root、metadata及receipt都须为新的绝对路径，父目录先存在；生命周期共用20分钟，关闭viewer同时关闭自有host并等待在途工作。真实来源将`--synthetic`换为`--source-root`，仅传明确授权的独立root。启动器自动向viewer注入host凭据与来源fresh-check，在准备、批准、交付及缓存回看时重新读取只读来源并核对投影。此链明确是独立离线快照的本机复核，不冒充日常Session的原库CK原子派发绑定。

生成使用全新的专用host root，增加`--author-review`启动参数；真实模式仍由可信启动器提供`--real`、origin、model与专用key-env。普通生产API和A合成lab均不开放该评阅路由。viewer通过`--generation-credentials 'E:\Lab\fresh-review-host\credentials.json'`读取本机host凭据；浏览器只持本机viewer临时capability，不接收模型密钥或host bearer。real模式还需明确origin、model、key-env与可选timeout-secs；启动不探测外部鉴权或自动生成。缺少生成服务时，普通回复CLI拒绝启动；只有显式`--browse-only`才打开标明“资料回看”的无生成页面。

本次回复意图复用生产ReplyIntent，支持接受、拒绝、暂缓、只回答、自定义，补充事实最多60个Unicode字符；自定义须非空。意图/事实与材料、隐藏词一起进入生产预览，改变任一项撤销旧批准。默认仍为只回答；历史实际回复不能代替本次意图。缓存回看恢复该稿原条件，补充事实只在内存，不入评分回执。

每条操作为“预览本条外发内容”→核对完整生产body_preview、origin/model及网关说明→“批准本条并生成”。单次批准沿用核心prepare TTL、operation owner与物理取消；切换样本、修改材料或来源改变撤销旧批准，导航不自动start。未知派发状态不重试。整组所有历史实际回复从全部模型上下文中排除；不包含未来消息、reference或事件ID。

控制文件放当前用户私有目录，URL含本机临时capability，不贴聊天或日志。viewer只在内存保留正文与已交付草稿供切换查看，最长20分钟；到期/关闭清理，不声称JS字符串可物理擦除。关闭时独占新建评分回执，仅含ID、评分、时间、actual_source、fallback、host_mode、operation、usage和质量资格，不含正文或自由文本。尚未生成只能标“未生成”。端点空内容/拒绝/解析失败产生的T1模板明确显示“未得到模型回复”，phase为generation_incomplete；回看缓存也不升级为成功，前四档质量评分在UI和API均拒绝。回执保留actual_source/fallback/usage，但模板generated=false；fake/template不计真实B质量。Memory扩展仍以B组真实生成后的作者五档评分为前置。
## 作者本人终端入口（D123）

支持 Windows PowerShell 5.1（`powershell.exe`）和 PowerShell 7；脚本以带 BOM 的 UTF-8 保存，5.1 无需安装 pwsh。从任意目录运行，所有新产物放在 `E:\SoulSyntheticLab\author-runs\时间-GUID\`。
脚本不会构建或探测真实鉴权。real 模式先要求显式 `-Origin`，在任何凭据读取、来源目录检查或进程启动前验证；缺失输出 `REAL_ORIGIN_REQUIRED`，格式不符输出 `INVALID_REAL_ORIGIN`，均退出 1 且不回显输入。之后缺 key 只输出 `DESIGNATED_KEY_ENV_UNAVAILABLE` 并退出 1。
二进制按各自本地 workspace 依赖闭包，先核相关源码修改时间，再核构建后相关提交；过旧只给一条 `cargo build --locked ...` 命令，由主线程运行。
复用当前 checkout 的 `target`，缺失时复用既有 `E:\SoulSyntheticLab\project-reset-20261025\current-target`。

仅供 agent 自测的两条命令（B 自动用 `--synthetic`，就绪后调用已有 close，不批准、不生成、不评分）：

```powershell
$ErrorActionPreference = 'Stop'
powershell.exe -NoProfile -File E:\Project\Soul\scripts\s1-http-lab\author-real-run.ps1 -Fake -Group A -Requests 1
if ($LASTEXITCODE -ne 0) { throw 'Author A fake self-test failed' }
```

```powershell
$ErrorActionPreference = 'Stop'
powershell.exe -NoProfile -File E:\Project\Soul\scripts\s1-http-lab\author-real-run.ps1 -Fake -Group B
if ($LASTEXITCODE -ne 0) { throw 'Author B synthetic self-test failed' }
```

作者真实运行：A、B 均须以 `-Origin` 明确传入本次已授权的 HTTPS origin；脚本不内置真实端点。仅接受规范 authority，不含 userinfo、路径（包括末尾 `/`）、query、fragment 或空白；默认 `:443` 规范化后省略，其他有效端口保留。fake 无需 Origin，传入 Origin 会固定拒绝为 `FAKE_MODE_CANNOT_CONFIGURE_REAL_ORIGIN`。
A 另传 `-BudgetUsd`（正数，必填；现有协议接受未知费用，美元预算不能技术强制，只限制请求数）；
B 另传 `-SourceRoot`（已授权的独立测试库绝对目录，必填），在自动打开的浏览器逐条核对本次材料、补隐藏词、批准并评分，最后点关闭。
`-KeyEnv` 默认 `XHH_API_KEY`。密钥只从作者进程环境传给 host，不在参数、报告或终端输出中出现。
A 的既有报告含合成材料与模型草稿；控制台及新增 receipt 只投影计数、source、usage覆盖与耗时；B 正文仅在既有 viewer 内存中。

上游 HTTP 401 在核心里是失败，无模板降级；A 首次失败停止并退出 1，不重试。
B 在服务内从既有终态 `/result` 的固定拒绝识别上游 401，先锁定整个会话再清当前操作；取消、失效、切换和修改条件均不能清锁或再次生成。viewer 与 host 走既有关闭和物理结算，作者入口只输出一次 `UPSTREAM_HTTP_401` 并退出 1。
若结果诊断不可达或格式未知，则锁定并报告 `GENERATION_FAILURE_DIAGNOSIS_UNKNOWN_NO_RETRY`，不冒称已排除 401；若已知 401 但结算未知，则报告 `UPSTREAM_HTTP_401_WITH_SETTLEMENT_UNKNOWN`，不冒称已清理。
运行错误停止本次会话；成功 HTTP 但内容缺陷导致的模板回退仍可按“未生成”评分。没有改变批准协议或增加外发材料。
