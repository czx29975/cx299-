# -*- coding: utf-8 -*-
"""一条命令跑全量回归：每个测试文件在独立子进程 + 独立临时库里跑，互不污染。

    python tests/run_all.py

输出每个文件的“通过 / 失败 / 跳过”和总计；有失败时退出码为 1。
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["test_smoke.py", "test_safety.py", "test_schema_contract.py"]


def run_one(name):
    proc = subprocess.run([sys.executable, os.path.join(HERE, name), "-v"],
                          cwd=HERE, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    m = re.search(r"Ran (\d+) tests? in", out)
    ran = int(m.group(1)) if m else 0
    fail = 0
    err = 0
    skip = 0
    mf = re.search(r"failures=(\d+)", out)
    me = re.search(r"errors=(\d+)", out)
    ms = re.search(r"skipped=(\d+)", out)
    if mf:
        fail = int(mf.group(1))
    if me:
        err = int(me.group(1))
    if ms:
        skip = int(ms.group(1))
    ok = "OK" in out and not fail and not err and ran > 0
    passed = max(0, ran - fail - err - skip)
    return {"file": name, "ran": ran, "passed": passed, "failed": fail + err,
            "skipped": skip, "ok": ok, "code": proc.returncode, "output": out}


def main():
    results = []
    for f in FILES:
        results.append(run_one(f))

    total = {"ran": 0, "passed": 0, "failed": 0, "skipped": 0}
    print("=" * 72)
    print("  安语 · 全量回归（%d 个测试文件，独立子进程 + 独立临时库）" % len(FILES))
    print("=" * 72)
    for r in results:
        status = "OK" if r["ok"] else "FAILED"
        print("  %-26s 运行 %2d  通过 %2d  失败 %2d  跳过 %2d  [%s]"
              % (r["file"], r["ran"], r["passed"], r["failed"], r["skipped"], status))
        for k in total:
            total[k] += r[k]
    print("-" * 72)
    print("  合计：运行 %d 项，通过 %d，失败 %d，跳过 %d"
          % (total["ran"], total["passed"], total["failed"], total["skipped"]))
    if total["failed"] or any(not r["ok"] for r in results):
        print("  结果：FAILED（有失败用例，详见上面的文件输出）")
        for r in results:
            if not r["ok"]:
                print("\n-------- %s --------\n%s" % (r["file"], r["output"][-4000:]))
        return 1
    print("  结果：全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
