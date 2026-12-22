# M8 方案（AI 自拟，待人工复核）

- `tests/run_all.py`：对 `test_smoke.py / test_safety.py / test_schema_contract.py` 逐个起独立子进程（各自独立临时库），解析 unittest 输出的 Ran/failures/errors/skipped，汇总打印每文件与总计；有失败则打印失败文件末尾输出并以非 0 退出。
- 文档：`AGENTS.md`（约束、接口表、文件地图、命令、禁止清单、改动流程）；README 末尾追加「工程与验收（M0–M8）」；`docs/pending-manual.md` 按「外部开通 / 真人事项 / 线上正式环境操作 / 未发生的流程性证据」四类列全；`docs/retrospective.md` 以 `git log` 实际提交号+踩坑记录成文。
- 许可证/依赖：读 `LICENSE` 首部（Apache-2.0）；AST 解析 `app/*.py` 的 import 顶层模块，与 `sys.stdlib_module_names` + 项目内模块比对，输出第三方=无、requirements.txt=False。
- 同步：先 `sync_cloud.py` 预览→`--apply`；前后记录 `cloud/data/anyu.db` 与 `cloud/config.json` 的 SHA-256 前 16 位核对未变；同步后再预览应为 0 差异；对 cloud 代码 `py_compile`、对 cloud JS `node --check`。
- 封包：M8 提交后打 annotated tag `v1.0.0-course`，并核对 `git tag -l` 与 `git log --oneline --decorate -1`。
