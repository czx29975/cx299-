# -*- coding: utf-8 -*-
"""M0 基线验证：按 README 路径启动一次真实服务（独立临时库），跑通
初始化 → 三端登录 → 老人 SOS 建单，并把关键响应打印出来。

    python scripts/verify_baseline.py
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PWD = "Baseline@2026"
PORT = "18090"
BASE = "http://127.0.0.1:%s" % PORT


def call(method, path, body=None, cookie=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, json.loads(r.read()), r.headers.get("Set-Cookie")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw), None
        except Exception:
            return e.code, raw.decode("utf-8", "replace"), None


def main():
    tmp = tempfile.mkdtemp(prefix="anyu-m0-")
    env = dict(os.environ)
    env["ANYU_DB_PATH"] = os.path.join(tmp, "baseline.db")
    env["ANYU_PORT"] = PORT
    env.pop("PORT", None)
    env.pop("ANYU_CLOUD", None)
    proc = subprocess.Popen([sys.executable, "server.py"], cwd=os.path.join(ROOT, "app"),
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    ok = False
    try:
        for _ in range(80):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        print("[1] 服务启动，健康检查:", call("GET", "/api/health")[1])

        st, js, _ = call("POST", "/api/setup", {
            "elder": {"name": "基线验证老人", "display": "基线", "age": 79},
            "elder_login": {"phone": "13800009001", "password": PWD},
            "family": {"name": "基线家属", "phone": "13800009002", "password": PWD, "relation": "子女"},
            "community": {"name": "基线社区", "phone": "13800009003", "password": PWD},
            "meds": [{"name": "基线药", "time": "08:00", "dose": "1 片"}],
        })
        print("[2] 初始化:", st, js)
        eid = js["elder_id"]

        sessions = {}
        for role, phone in (("elder", "13800009001"), ("family", "13800009002"),
                            ("community", "13800009003")):
            st, js, ck = call("POST", "/api/auth/login", {"phone": phone, "password": PWD})
            print("[3] 登录 %-9s -> %s %s elder_id=%s" % (role, st, js.get("user", {}).get("role"), js.get("user", {}).get("elder_id")))
            assert st == 200, js
            sessions[role] = ck.split(";")[0]

        st, js, _ = call("POST", "/api/sos", {"reason": "基线验证：老人按下求助按钮"}, sessions["elder"])
        print("[4] 老人 SOS ->", st, js)
        aid = js["alert_id"]

        st, js, _ = call("GET", "/api/alerts/%d" % aid, cookie=sessions["family"])
        print("[5] 家属读取工单 ->", st, "status=" + str(js.get("alert", {}).get("status")),
              "elder_id=" + str(js.get("alert", {}).get("elder_id")),
              "events=" + str(len(js.get("alert", {}).get("events", []))))
        assert st == 200 and js["alert"]["elder_id"] == eid and js["alert"]["status"] == "pending"

        dbp = env["ANYU_DB_PATH"]
        c = sqlite3.connect(dbp)
        print("[6] 库内核对: alerts=%d alert_events=%d" % (
            c.execute("SELECT COUNT(*) FROM alerts").fetchone()[0],
            c.execute("SELECT COUNT(*) FROM alert_events").fetchone()[0]))
        c.close()
        ok = True
        print("[RESULT] baseline=PASS")
        return 0
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=8)
        except Exception:
            proc.kill()
            out = ""
        tail = "\n".join((out or "").strip().splitlines()[-8:])
        print("[server log tail]\n" + tail)
        shutil.rmtree(tmp, ignore_errors=True)
        if not ok:
            print("[RESULT] baseline=FAIL")


if __name__ == "__main__":
    sys.exit(main())
