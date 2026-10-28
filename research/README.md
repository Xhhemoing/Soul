# Soul 研究机制

D122 起，调研、实验、测量统一在这里登记。目的：每个实验都对应产品数据主链的一环，先写清问题和判定方法再运行，结果结构化保存，结论能直接变成产品决定。

## 目录

```
research/
  README.md                 本页：流程与字段
  registry.md               实验总表（由 tools/registry.mjs 生成，不手改）
  experiments/
    _template/card.md       新实验卡模板
    EXP-xxx-<slug>/
      card.md               问题、假设、数据集、指标、停止条件、结论
      runs/<日期>-<序号>.json 每次运行一份结构化记录
  datasets/registry.md      数据集登记
  analyses/                 跨实验复核（按日期命名，只用仓库内材料）
  tools/registry.mjs        生成 registry.md 并校验卡片与运行记录
```

实验目录里也可以放运行脚本、说明和不属于标准运行记录的汇总文件（例如 EXP-006 的 `*.summary.json`）；`runs/` 只放标准运行记录，校验器会逐个检查。多条件实验（EXP-006–009）的做法是：`metrics` 只放覆盖计数，各条件的结果放在 `results` 等额外字段里，校验器不检查额外字段。

本机检查：`node research/tools/registry.mjs --check` 和 `node --test research/tools/registry.test.mjs`。

## 流程

1. **提问**：问题必须来自主链某一环的真实卡点（接入 / 存储 / 处理 / 索引 / 选取 / 模型 / 界面）。没有对应环节的实验不立项。
2. **写卡**：复制 `_template`，写清假设、数据集、条件、指标、**预期**和**停止条件**（运行前写好，运行后不改）。`status: planned`。
3. **运行**：每次运行写一份 `runs/*.json`，包括失败、中断和缺测；原始输出放仓库外，记录里写位置。`status: running`。
4. **分析**：在卡片“结论”一节写结果、限制，以及对产品的决定（采纳 / 否决 / 待定）。需要拍板的写入 [DECISIONS](../docs/DECISIONS.md)，卡片 `decision` 字段填编号。`status: done` 或 `abandoned`。
5. **登记**：运行 `node research/tools/registry.mjs` 更新总表。加 `--check` 只校验不写入。

## 卡片字段（`card.md` 开头的 front matter）

| 字段 | 取值 |
| --- | --- |
| `id` | `EXP-001` 起递增；历史实验补登用 `HIST-001` 起 |
| `title` | 一句话问题 |
| `stage` | `connector` / `store` / `process` / `index` / `context` / `model` / `ui` |
| `status` | `planned` / `running` / `done` / `abandoned` |
| `dataset` | `datasets/registry.md` 中的编号，多个用逗号分隔 |
| `metrics` | 主要指标名，逗号分隔；运行记录的 `metrics` 用同名键 |
| `decision` | 对应决定编号，或 `待定` |
| `created` | 日期 |
| `source` | 仅历史补登：原始记录的仓库内路径 |

## 运行记录字段（`runs/*.json`）

```json
{
  "exp": "EXP-001",
  "date": "2026-10-26",
  "sha": "提交 SHA；有未提交修改时加 +dirty",
  "dataset": "DS-001",
  "config": { "条件名": "取值" },
  "status": "ok | failed | interrupted | partial",
  "metrics": { "指标名": 0.0 },
  "missing": ["未测或不可用的指标及原因"],
  "raw": "仓库外原始输出位置",
  "notes": "一两句说明"
}
```

缺测写进 `missing`，不填 0。失败的运行同样保留。

## 数据边界

- 合成数据集可直接运行。
- 真实数据集只在 `datasets/registry.md` 登记编号、位置与授权范围，数据本身不进仓库；每次使用都要有作者对该任务和来源的授权（见 [AGENTS](../AGENTS.md#安全红线不因简化而删除)）。
- 运行记录与卡片不写正文、姓名、账号或可反推对象的备注。
