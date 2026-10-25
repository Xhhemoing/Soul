# QQ读取机制替换：独立只读评审与验证

日期：2026-10-24（America/Los_Angeles）。起点：`codex/soul-review-20261024` / `300ad958aa5b512fe70cb897b4db49310e15cb8d`，保留原S1 dirty；本次候选未提交。

## 任务与候选

作者要求改进QQ信息获取，替换数据不全、反复干预QQ的现有方式。候选为 `scripts/qq-readonly/` 的被动扫描、进程绑定/输出保护、逐行结构覆盖及历史快照预览；本机集成改动为 `E:/SoulFeedback/tools/s1-replay-intake/run-candidate-preview.ps1` 与 `preview_controller.mjs`。已有group mapping、窗口、strict资格、loopback能力及TTL沿用。完整方法和替代方案见[操作说明](../operations/qq-local-reading.md)。

近期完整结果：一次从正常运行进程取得访问能力，读取原获准快照，逐行保留状态，经原owner预览与关闭；不自动恢复旧debugger。本片不实现在线一致快照、云端历史或媒体补取，也不改变群聊产品语义/外发/研究留存授权。

## 独立评审

实际评审者：会话子Agent `review_qq_replacement`，`soul_reviewer`、`gpt-6.1-sol/high`。先读实际候选及依赖，再核对回执；只读，无实现写入、QQ操作或真实数据读取。

- 最终结论：覆盖内无剩余已定位阻塞。C#仅只读查询API、权限0x410，PID/image/creation绑定，消费前复验、finally关闭句柄；扫描限额、page HMAC、固定错误码及无debug fallback保持。
- 中途发现恢复flag未贯通：无flag也启用恢复。主线程先以 `test_quote_recovery_remains_explicit` 实际RED（4项中1失败，exit1），修复默认False及CLI传参后原4项GREEN（exit0）；评审定向复核关闭。
- 主线程原生合成反例发现consumer的Console输出可泄露候选。`consumer-output-red.log`实际1失败；保护回调抑制PS各流与Console.Out/Error、finally恢复后原反例1通过exit0。评审已复核最终增量。该反例只含固定合成key。
- 活进程内存变化当前会安全拒绝（READ_FAILED），尚无真实QQ反例；保留为兼容性限制，未凭推测引入跳页或宽松读取。
- 评审者执行纯内存Node VM+最小DOM实验，实际201行分页100/100/1，TTL清空后旧click/toggle不能重绘，exit0。主线程保存其原脚本并实际复跑exit0；该层不等于真实浏览器GC、休眠或Windows作者验收。

## 主线程运行证据

原始记录统一在 `E:/SoulSyntheticLab/qq-readonly-20261024/`；[run-record.md](E:/SoulSyntheticLab/qq-readonly-20261024/run-record.md)保存命令、失败、退出码与真实兼容验证结论。当前合成候选实际结果：

| 覆盖 | 命令/结果 | 证据 |
| --- | --- | --- |
| C#认证与扫描边界 | `pwsh -NoProfile -File scripts/qq-readonly/Test-ReadOnlyQQKey.ps1`，17项、exit0 | `passive-key-final.log` |
| 结构/范围/SQLCipher/CLI/原生接线 | 私有已安装Python3.12运行 `-B -m unittest discover -s scripts/qq-readonly -p test_*.py -v`，28项、exit0 | `python-final.log` |
| 控制通道 | `node --test scripts/qq-readonly/test_control.mjs E:/SoulFeedback/tools/s1-replay-intake/test_preview_controller.mjs`，14项、exit0 | `control-final.log` |
| 原PS控制字段与状态 | `pwsh -NoProfile -File E:/SoulFeedback/tools/s1-replay-intake/Test-CandidatePreviewControl.ps1`，27检查、exit0 | `powershell-control-final.log` |
| 原资格/解码/预览回归 | 在原工具目录运行 `python -B -m unittest discover -s . -p test_*.py`，40项、exit0 | `legacy-python-cwd-green.log` |
| 分页/过期旧事件 | `node E:/SoulSyntheticLab/qq-readonly-20261024/preview-pagination-experiment.cjs`，exit0 | `preview-pagination.log` |

`python-final`包含真实SQLCipher算法生成的合成加密库/BCL认证交叉核对、错误key拒绝及scratch清理、同源重复读取不碰旧work、CLI→HTTP→close，以及独立编译的合成 `QQ.exe`/实际Win32跨进程读取/读取后仍存活。不是实际QQ客户端测试。全部正文、账号、key均为合成fixture。

首次全原Python回归在仓库cwd运行，1/40失败：旧测试用相对 `candidate_preview.py` 启动子进程，实际exit2未找到脚本。保留 `legacy-python-final.log`；仅改正确cwd重跑原40项通过，未改旧实现/测试。前期缺模块RED、补测RED与查找错误同样保留。

## 未覆盖项

### 同次真实只读运行的补充核验

主线程通过同一owner实际执行一次Live，被动访问材料匹配原授权快照；`live-readonly-01.json`为 `CONSUMED / ReadOnlyScan / FINISHED / exit0`，主动请求关闭后 `preview_cleanup_confirmed=true`，stdout/stderr均0、controlError=false。关闭由主线程发本机POST完成，协议 `user_closed` 不代表作者亲自点击或人工验收。当前页未读入模型/截图，只有严格验证的安全计数投影进入记录。

真实结构分类 `2007 plain + 0 quoted + 1861 mixed + 849 non_text + 1408 undecoded = 6125`；直接文字片段3868、未知字段2710为另两维度。automatic qualified仍0/15，context incomplete14、human reviewed0。本次未投影recovery summary，原strict0保留为历史事实，不补认一次新strict统计。

`qq-process-final.json`记录QQ前后8/8、原PID+创建时刻仍存7个、配置主进程唯一且身份保持；一个子进程变化未归因，不能写成所有QQ进程未变。原只读评审者随后只核对这两份安全JSON，读取exit0，确认分母/终态与限定的主进程结论无矛盾。

这次证明当前安装版本/原快照的一次真实只读链完成，尚不能证明长期闪退改善。完整云端历史/媒体、在线一致快照、作者浏览器/原生体验/TTL自然到期、R4质量、根与desktop完整构建及G-L/G-W/G-M没有由这些局部检查签发。本轮无安装、QQ补丁、提交、推送、合并或发布。
