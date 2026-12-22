# M1 意图（2026-12-22）

在不污染 `main` 的前提下，用独立实验分支真实演练一次「误改 → 单文件恢复 → 有效修改保留」：
- 制造两处改动：一处是应保留的有效修改（`app/config.py` 注释），一处是无关错误（`app/sms.py` 漏冒号导致 SyntaxError）；
- 用 `python -m py_compile` 发现错误；
- 只对 `git restore app/sms.py` 一个文件恢复；确认 `config.py` 的有效修改仍在；
- 演练后回 `main` 并删除实验分支。
