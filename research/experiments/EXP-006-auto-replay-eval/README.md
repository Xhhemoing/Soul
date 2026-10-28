# EXP-006 运行方式（公开数据 pilot）

脚本从当前目录读取 CPED 的 CSV，并把含全文的逐例结果 `results_*.json` 写到当前目录。这两类文件都不在 `.gitignore` 里，所以要在仓库外的临时目录运行，用完整路径调用脚本；脚本按自身位置找到仓库内的 `crates/soul-policy/src/e1.rs`。

```pwsh
$ErrorActionPreference = 'Stop'
$repo = (git rev-parse --show-toplevel)
if ($LASTEXITCODE -ne 0) { throw 'not inside the Soul repository' }
$work = Join-Path $env:TEMP 'exp006-cped'
New-Item -ItemType Directory -Force -Path $work | Out-Null
Push-Location $work
try {
    foreach ($f in 'train_split', 'valid_split', 'test_split') {
        Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/scutcyr/CPED/main/data/CPED/$f.csv" -OutFile "$f.csv"
    }
    python -B (Join-Path $repo 'research/experiments/EXP-006-auto-replay-eval/cped_pilot.py') gpt-6.1-sol gpt-5.6-sol
    if ($LASTEXITCODE -ne 0) { throw 'cped_pilot failed' }
} finally {
    Pop-Location
}
```

- 两个参数依次是生成模型和裁判模型。端点取 `SOUL_EVAL_ENDPOINT`，未设置时用脚本内的缺省地址（`cped_pilot.py:10`）；key 取 `SOUL_T3_KEY`，未设置时不发鉴权头。
- 脚本直接调用端点，不经 soul-egress、脱敏和单次批准，只用于公开数据。重跑会产生真实外发，需要作者对这次任务授权（AGENTS 安全红线、D123）。
- `chat()` 对任何错误（包括 401/403）都试满 3 次，然后写入错误文本并继续其余调用，不满足 AGENTS“被拒绝或返回 401 时停止”的要求。重跑前先改成遇 401/403 立即停止，并作为新的运行登记。
- `cped_round2.py` 的入库副本缺少 `SOUL_V2` 的加载和鉴权头，不能原样运行；复现前先按 `cped_pilot.py` 补齐，并作为新的运行登记。
- CPED 数据和逐例结果不入库。标准运行记录在 `runs/`；原汇总保留为本目录的 `2026-10-27-cped-pilot.summary.json` 和 `2026-10-27-cped-round2.summary.json`。
