# 环境基线（M0，2026-12-22 实测）

| 项 | 实测值 |
|---|---|
| 工作区 | `D:/AI语音养老服务助手`（Windows，Git Bash） |
| Python | 3.13.14，仅标准库，无 requirements.txt/第三方依赖 |
| Git HEAD（动手前） | `b0fc6d6` fix(security): 补上多户数据隔离…（M0 之前的最新提交，未改写） |
| 分支 | `main` |
| 数据库 | `app/data/anyu.db`，22 张表，users=6 / elders=2 / alerts=22 / meds=4 / messages=53 |
| 数据库备份 | `app/data/anyu-2026-12-22.db.bak`（第一批后）、`app/data/anyu-2026-12-22-m0.db.bak`（M0 开始前），原库 SHA-256 前 16 位 `3e8c6f7c7c6f4961` |
| 现有测试 | `python tests/test_smoke.py` → Ran 7 tests, OK（10.164s） |
| app→cloud 差异 | `python scripts/sync_cloud.py`（预览）→ 新增 0，修改 0，相同 33，云端多余 0（第一批已同步） |
| 服务启动 | `python app/server.py` 或根目录 `启动安语.cmd`；HTTP 8080，HTTPS 8443（有证书时） |
| 线上包 | `cloud/`（与 app 同步，`cloud/data/` 不被同步脚本触碰，且被 .gitignore 忽略） |

## 已知环境事实
- 短信网关、语音外呼、大模型 Key、企业微信 webhook **均未配置**；本地模式下短信为 console 模式（仅本机回环可回显 dev_code），在线托管模式为 `none`。
- `app/data/`、`app/certs/`、`*.db`、`*.key/*.pem`、含分享码的 `访问安语.url` / `访问二维码.png` 均在 `.gitignore` 中；`app/certs/anyu.crt` 已 `git rm --cached`。
- 测试使用 `ANYU_DB_PATH` 指向临时文件，不触碰 `app/data/anyu.db`。
- 历史提交 `78f1403` 中含旧分享码，已在第一批报告为需人工轮换，M0 不改写历史。

## M0 干净环境验证
命令：`python scripts/verify_baseline.py`，原始输出见 `evidence/M0/test-result.txt`。
结论：临时空库启动 → `/api/setup` 初始化 → 三端（elder/family/community）密码登录成功 → 老人 `POST /api/sos` 建单 → 家属读取工单 status=pending、elder_id 一致 → 库内 alerts=1、alert_events=1。`[RESULT] baseline=PASS`。
