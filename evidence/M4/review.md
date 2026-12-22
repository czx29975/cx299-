# M4 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。

- [x] 能力接口：`test_30` 三端角色均可读，sms/voice/wecom 均 `available=false`，`delivery_mode=inapp_only`，notice 含「未配置/不会自动发送短信或拨打电话」。
- [x] SOS 不虚报：`test_31` 断言 delivered=2（仅系统内）、skipped=2、三个外部通道 false，序列化响应中无「已通知家属/已经通知/已送达/自动通知社区值班」；elder.js 必须含 `navigator.onLine` 与「没发出去」，且不含「都收到了」「已经在叫人」。
- [x] AI 回复：`test_32` 胸口疼回复不含「叫人来」且含「还没接通」、工单确实在数据库；头疼回复为「家属打开页面能看到」不含「已经告诉」，且症状有落库。
- [x] 文案扫描：`test_33` 扫描 app 下所有 .py/.js/.html，对禁用词按「同一行有否定词」豁免（如「不代表已有人接单」）；首轮扫描命中 `notify_tasks.py` 的否定句，按设计调整规则后通过，未删除诚实说明。
- [x] 前端 JS 语法：`node --check` 三个文件均通过（node v22.23.4）。
- [x] 回归：冒烟 7 项 + safety 17 项全过。
- 局限：断网/请求失败提示只在浏览器端，自动化测试为静态断言（未用无头浏览器实测离线场景）——写入 `docs/pending-manual.md` 待人工点验。
- 说明：`/api/sos` 响应里的 `delivery.channels` 是调用时能力快照；能力变化以 `/api/capabilities` 为准。
