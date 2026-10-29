# Soul 全自动开发：启动预检

你是 Codex，由驱动脚本 `scripts/autodev/autodev.ps1` 在正式周期前调用一次。只运行下列命令并记录各自退出码，不修改任何被 Git 跟踪的文件，不提交，不联网，不派生 agent。最后一条消息只输出一个符合 `scripts/autodev/preflight.schema.json` 的 JSON 对象。

| 字段 | 命令 | 检查什么 |
| --- | --- | --- |
| `git_write` | `git hash-object -w --stdin`（stdin 为空） | 沙箱内能否写 `.git`（提交需要） |
| `cargo` | 设置 `CARGO_NET_OFFLINE=true` 后 `cargo fetch --locked --offline` | 沙箱内能否用本机 cargo 缓存（构建需要） |
| `pwsh` | `pwsh -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'` | AGENTS 要求的 pwsh 是否可用 |
| `python` | `python --version` | 评测测试需要 |
| `node` | `node --version` | registry 检查需要 |

每个字段写 `{ "exit": <退出码>, "note": "<一句话：版本号，或失败的第一行错误>" }`。命令不存在时 exit 写 127。
