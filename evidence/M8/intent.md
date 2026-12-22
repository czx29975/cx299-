# M8 意图（2026-12-22）

封包与验收：
1. 一条命令跑全量回归（≥10 个核心用例），报告通过/失败/跳过数；
2. 写 `AGENTS.md`（意图、三不、接口、关键文件、运行与测试命令、禁止事项）；
3. 完善 README（环境、运行、测试、三不、已知限制、待人工）；
4. 许可证与依赖检查（LICENSE、第三方依赖）；
5. `scripts/sync_cloud.py --apply` 同步 app→cloud，逐项核对差异，不动 cloud/data、不覆盖线上专有配置；
6. 基于真实 Git 历史写 `docs/retrospective.md`；
7. 汇总 `docs/pending-manual.md`（未发生事项一律如实列出）；
8. 全部验收通过后打 tag `v1.0.0-course`；未通过则不打并如实报告。
