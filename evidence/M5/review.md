# M5 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。

- [x] 覆盖范围：`test_40` 断言 sos.create / notify.delivered×2+ / notify.skipped×2+ / ack.create（家庭+社区）/ alert.close 均在审计中，且 at 以 Z 结尾、actor 齐全、target_type=alert。
- [x] 不记敏感内容：同一测试用 `测试：隐私症状胸痛` 作为求助原因、`老人自述无外伤` 作为结案结果，断言审计序列化文本不含手机号全号、密码、验证码、sharecode、胸痛、无外伤。
- [x] 可查询与过滤：按 action=ack.create 过滤、`at_local` 本地时间存在。
- [x] 访问控制：`test_41` 老人 403、家属 403、匿名 401、社区 200。
- [x] 重复与升级：`test_42` sos.duplicate（merged）、escalation.timeout（marked + only_marked=1）。
- [x] 回归：冒烟 7 + safety 20 全过；`node --check` console.js 通过。
- 说明：`test_40` 初次运行因审计按 id 倒序导致「第一条 ack 角色」断言与预期相反，改为断言角色集合 {family, community}，未放宽覆盖范围。
- 局限：`audit.py` 的 scrub 是兜底，调用方已不传敏感原文；审计写入在 notify_tasks 中为失败不阻塞主流程（打印日志）。
