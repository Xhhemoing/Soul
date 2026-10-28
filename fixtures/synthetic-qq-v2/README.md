# DS-009：回放缺口与目标绑定的合成例

EXP-010 的本地计数诊断夹具；所有人、ID、时间和消息都在 `make_fixture.py` 中编造，未读取真实来源。数据库、export和replay在测试临时目录生成，不将数据库或正文输出入库。`expected.replay.json` 为2a完整期望；`expected.source.json` 的 `common` 与各 `variants` 的 `quote_classification` 合并后为2b逐例完整期望。来源行和各边界反例的手算见 [cases.md](cases.md)。

固定手算：目标Alice轮两条30/40秒，参考owner轮两条60/70秒，末→首间隔20秒，两轮跨度各10秒；C12其他发言者Bob共1人。C12区间[10,40]有NULL行1条；目标参考开区间(40,60)有仅表情1条（`media_only`）和仅引用1条（`non_text_other`）。文字+表情的参考行保留文字，不计排除行。

`earlier_export` 变体体现多peer、非紧邻回复：owner/8引用Carol/1，期间经过Bob/2、Alice/4+5；原构造器仍按位置选Alice为目标。诊断输出earlier_export=1、position_target=0，证明引用绑定与位置目标不一致；它不自动改变目标，也不把元数据绑定等同于完整真实回复意图。`c12_other` 则引用Bob/2，输出c12_other=1。

测试命令（仅本地Python，无模型/网络/Rust）：

```powershell
$ErrorActionPreference = 'Stop'
python -B -m unittest discover -s scripts/qq-readonly -p test_replay_gap_diagnostic.py -v
if ($LASTEXITCODE -ne 0) { throw 'DS-009 regression failed' }
```

2a/2b作者命令模板与实际加密源限制见 [诊断说明](../../scripts/qq-readonly/replay_gap_diagnostic.md)。2b须填写原窗口及原typed partition(s)，CLI仅支持已有可读普通SQLite；纯连接入口允许作者传入已建立的query_only连接，但本轮未验证SQLCipher或真实QQ链路。

分区与窗口的读取约束落实在每个正文SQL的typeof+value及原start/end条件中，同时适用于窗口和身份点查。TEXT列亲和性反例由row_factory实际观测异type正文返回0行，并观测解码0行；窗口前NULL引用候选也返回0行、解码0行并归unresolved。仅元数据seq唯一性可跨原窗口查询。未知SQL形状或不同群参数被适配器拒绝。旧候选查询后才校验、曾返回10行的失败证据和曾点查窗口前11号行的失败证据保留，不能用旧绿色结果替代这次23项回归。
