# M8 审查（2026-12-22）

审查者：**AI 自检**；用户本人审查：待审查；Muse：待验收。未发生同伴试用、MR、盲测、现场实操（见 `docs/pending-manual.md`）。

- [x] 全量回归：`python tests/run_all.py` → 3 个文件、**运行 37 / 通过 37 / 失败 0 / 跳过 0**，退出码 0；核心用例覆盖远超 10 项（登录权限、跨户拒绝、SOS 创建、去重、持久化重启恢复、ACK/并发/升级、结案必填、网关不可用、断网/失败提示文案、审计、签到、守护模式、Schema/迁移/回滚）。
- [x] 干净环境验证：`scripts/verify_baseline.py` → `[RESULT] baseline=PASS`（响应中 `delivery.counts.pending=4` 为刚建单时的真实快照，后续由任务循环推进）。
- [x] AGENTS.md 六要素齐全；README 增补环境/运行/测试/三不/已知限制/待人工；`docs/pending-manual.md` 完整列出未发生事项。
- [x] 许可证 Apache-2.0；第三方依赖：无（仅标准库+项目内模块）；无 requirements.txt。
- [x] app→cloud：新增 3（audit/notify_tasks/timefmt）+ 修改 12，云端多余 0；`cloud/data/anyu.db` 与 `cloud/config.json` 哈希前后一致；二次预览 0 差异；cloud `py_compile` 与 `node --check` 通过。
- [x] 复盘基于真实提交号（`b0fc6d6`…`6d32c82` 与本提交）与真实踩坑记录，未虚构。
- [x] 提交范围：仅本里程碑文件；无数据库/证书/密钥/分享码（M8 不涉及新增敏感项）。
- 遗留：全部登记在 `docs/pending-manual.md`；正式库未迁移、托管未重新部署、外部通道未开通。
