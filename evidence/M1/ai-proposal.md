# M1 AI 方案

- `git switch -c exp/m1-recovery-drill` 建独立分支（对齐当前 `d9e19f1`）。
- 用 Python 改写两处：`config.py` 顶部加一条演练注释（有效修改）；`sms.py` 的 `def normalize(phone):` 删掉冒号（真实语法错误，不依赖注释缩进这种不会报错的假错误——第一次演练发现注释缩进不触发 SyntaxError，已重做为漏冒号）。
- 观察点：`py_compile` 先过 config 再挂 sms；`git restore app/sms.py` 后两文件都过编译，且 diff 只剩 config.py；随后在实验分支提交有效修改，切回 main 校验 HEAD 未变并删除分支。
- 未使用 `git add .` / `reset --hard` / `clean -fd` / `restore .`。
