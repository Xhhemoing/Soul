# EXP-006 运行方式（公开数据 pilot）

```bash
cd research/experiments/EXP-006-auto-replay-eval
for f in train_split valid_split test_split; do curl -sLO https://raw.githubusercontent.com/scutcyr/CPED/main/data/CPED/$f.csv; done
python3 cped_pilot.py gpt-6.1-sol gpt-5.6-sol   # 生成模型 裁判模型；端点 key 由网关/环境注入
```
CPED 数据不入库。结果汇总见 runs/。
