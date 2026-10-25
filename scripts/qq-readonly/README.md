# QQ只读获取与结构覆盖

本目录替换作者本机S1工具链的调试取钥，供现有 `E:/SoulFeedback` 限定群读取/临时预览使用。它依赖已有私有运行配置、SQLCipher 4.6.1/Python 3.12及仓库外的严格资格与loopback预览工具，不是通用QQ导出器或已发布的Soul产品适配器。

当前默认Live已使用 `online_source.py` 直接读取正常运行QQ的本机已提交数据；旧快照仅为授权身份锚点与缺失对照。每次页面请求新建短读事务，成功后5秒再刷新，保留原TTL，不要求退出QQ。

- `ReadOnlyQQKey.cs`：只读打开一个已绑定进程，有限扫描候选，以获准历史快照的page 1 HMAC认证；验证后仅进入一次consumer，不返回/记录key。
- `QQReadOnlyPreparation.psm1`：按配置exe路径选择唯一QQ主进程，捕获创建时刻，保护PowerShell/Console输出，返回固定安全状态。无登录库读取、提权、QQ重启或调试fallback。
- `message_coverage.py`：逐行解析直接消息元素，未知/媒体/失败保留状态；不递归引用缓存、不下载资源、不提高严格资格。
- `snapshot_source.py`：复用原限定群/窗口与资格器，每次创建独立加密临时副本；将完整行分母和逐行片段加入原本机临时预览，明确标为历史快照。
- `native/qq_offset_vfs.c`、`native/build-vfs.ps1`：利用已有SQLCipher实例加载只读1024偏移VFS，WAL/锁/只读SHM由系统VFS处理。构建仅用已安装MSVC/SDK，不安装新依赖；生产prod.dll与测试writer.dll严格分离，当前只支持小于1GiB的已知布局。
- `online_source.py`：固定原授权群号、当前主键点查会话分区后按索引读取七天滚动窗口。source_state为online_committed，资格not_run；主库、缓存和FTS投影分开，缺失不猜填。
- `storage_diagnostics.py`、`cached_body.py`、`fts_projection.py`：分别区分物理NULL/真正解码失败、精确绑定40900缓存、精确绑定普通FTS内容表41701。原总数、eligible子集、未匹配与来源不可用保留独立含义。
- `missing_metadata.py`：只读原缺失身份与同群对照的有界枚举/存储类型、跨ID配对和最近会话ID交集；不取附加列/最近预览正文，不推定NULL原因。
- `profile_online.py`：专用诊断进程内的两次刷新计时与实际EXPLAIN固定分类，补丁/正文引用始终清理；不能与同进程其它刷新并行。`--with-sources`仅在计时后补元数据来源检查，不是新的后台采集模式。

当前使用方法、授权范围、外部方案对比与真实验证缺口见[QQ读取操作说明](../../docs/operations/qq-local-reading.md)。默认入口已接到仓库外的 `E:/SoulFeedback/tools/s1-replay-intake/run-candidate-preview.ps1`，控制器及HTTP生命周期复用同目录 `preview_controller.mjs`、`candidate_preview.py`；这些本机集成修改与生成DLL没有自动随Git发布。源账号/群配置只在 `E:/SoulFeedback/s1-replay-intake-20261024/online-source-local.json`，不放仓库。

合成验证入口，均通过 `pwsh` 运行并检查退出码：

```pwsh
$ErrorActionPreference = 'Stop'
pwsh -NoProfile -File scripts/qq-readonly/Test-ReadOnlyQQKey.ps1
if ($LASTEXITCODE -ne 0) { throw 'Passive-key synthetic checks failed' }
python -B -m unittest discover -s scripts/qq-readonly -p test_snapshot_source.py
if ($LASTEXITCODE -ne 0) { throw 'Snapshot-source synthetic checks failed' }
node --test scripts/qq-readonly/test_control.mjs
if ($LASTEXITCODE -ne 0) { throw 'Control checks failed' }
```

`test_cipher_pipeline.py`须显式使用原私有配置所指的已有Python/SQLCipher运行时。它生成合成加密库，验证BCL认证与真实SQLCipher一致、重复读取/失败清理、CLI到loopback预览，并编译独立的 `TestQQProcess.cs` 为临时合成 `QQ.exe` 验证Win32只读路径和进程继续存活；该fixture没有QQ客户端、账号或真实消息。原始失败和结果见[本次运行记录](E:/SoulSyntheticLab/qq-readonly-20261024/run-record.md)。

在线/FTS完整验证命令及环境见 [qq-online运行记录](E:/SoulSyntheticLab/qq-online-20261024/run-record.md)与[独立评审](../../docs/reviews/2026-10-24-qq-online.md)。测试只用合成SQLite/SQLCipher、真实WAL并发和独立合成进程；真实观察另存安全计数，不保存正文或key。

已知边界：算法覆盖已验证的SHA512 KDF/HMAC_SHA1格式，活内存变化可能安全拒绝；同步系统调用不能抢占、GC不承诺安全擦除。当前读取是已绑定分区内本机已提交数据，不等于云端全历史/媒体；FTS投影可能滞后或拍平，不是完整40800。源库大于已支持布局、分区映射变化、身份不符或FTS不可用会保留明确缺口。
