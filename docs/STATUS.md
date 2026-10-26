# STATUS
更新：2026-10-26。当前排期见[重整计划§16](plans/2026-10-25-project-reset-plan.md#16-自动呈现回复效果与聊天角色2026-10-26)。

## 现在能用什么

| 能力 | 状态 |
| --- | --- |
| 本地工作台 | 本地日期/来源/发言人关键词回看、已批准任务续办与选材出处已推送 |
| A组合成 | 20条固定候选；reported prompt/completion/cached与约4.2k网关隐藏前置说明已接入 |
| B组展示（工程） | QQ式左右气泡与自动样本已实现；真实模型草稿0，尚未交付可评分结果 |
| 评阅起草 | 专用AuthorReview HTTP、完整外发预览、逐条单次批准、取消、五档评分；不发送聊天 |
| 只读来源 | Windows保护既有DB/WAL/SHM；缺件或活写者拒绝，不迁移/恢复/checkpoint/创建密钥 |

## 已证明什么

- 桌面React本轮未改，复用上轮完整前端78文件/918项与lint；不重复原生包/完整workspace。
- A parser4+never_sends4、Node18通过；缺测不补零，cached不重复计数，不用usage推美元费用。
- B只读首轮3失败已修：保护句柄后8项通过，含WAL/SHM exact bytes/mtime、拒writer/缺件及Unicode。
- AuthorReview HTTP8、Core意图3/工作槽12、B提取5通过；跨样本reference排除、12匿名群友区分覆盖。
- 实际Rust AuthorReview host→Node→合成prepare/approve/result/rating跑通，host=fake、quality_eligible=false；未作模型质量证明。
- 真实源20候选只读读取exit0；实查空页configured=false/idle/无任务无草稿，已停止该会话，不能计作效果交付。
- QQ布局以20条合成样本看图；最终Node35项/全脚本strict通过，含切换/撤回确认/丢响应/缓存条件/缺exe反例。

## 计划进度

- [x] A计量、B保护性只读与自动评阅界面、专用共享HTTP起草链。
- [ ] A真实20条：按作者更换凭据后的条件执行；未观察替换，未重试旧401。
- [ ] B逐条真实生成与作者评分；无需先挑数据，完整预览批准仍逐条保留。
- [ ] Memory扩展：仅以B组真实生成后的作者五档评分为前置。

## 卡在哪

- 作者确认端点可用；旧401来自本机凭据，本轮真实模型请求0，未试无关服务key。
- 旧库标识字典0可用/9不可用，未知标识可能残留；外发前实际预览可补隐藏词，不能声称完全匿名。
- 群内时间相邻不证明回复对象；离线源复核不冒充日常Session CK原子派发绑定。
- 独立复核关闭六组反例；all-targets Clippy旧研究示例2项dead_code失败；受影响检查通过，未称全仓通过。

## 下一步

先由开发方核通真实模型调用并交付实际草稿；空页不交作者评分。A凭据条件和B逐条外发批准保留，评分前暂停Memory。
