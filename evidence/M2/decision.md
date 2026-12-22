# M2 决策归档

- 采纳方案 A：SOS 与 notify_tasks 同 SQLite 事务落库；放弃异步补偿方案 B。
- 任务状态四态语义固定，作为三不原则①的代码基础；`delivered` 仅表示通道确认（inapp=系统内可见）。
- 去重窗口 120 秒；重试上限默认 2（inapp 为 1），间隔 30s×次数；`skipped` 不计重试。
- 新表时间统一 UTC ISO8601；旧表迁移留给 M6 契约与迁移脚本，不在本轮大改。
- 关联提交：见本里程碑提交（`feat(M2): …`）。验证命令与原始输出见 `evidence/M2/test-result.txt`。
