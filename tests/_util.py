# -*- coding: utf-8 -*-
"""测试公共设施：独立临时库 + 进程内真实 HTTP 服务 + Cookie 客户端。

不碰正式库：在 import config/db 之前把 ANYU_DB_PATH 指到临时目录。
"""
import http.cookiejar
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
APP = os.path.join(PROJ, "app")
if APP not in sys.path:
    sys.path.insert(0, APP)

TMP = tempfile.mkdtemp(prefix="anyu-safety-")
os.environ["ANYU_DB_PATH"] = os.path.join(TMP, "safety.db")
for _k in ("PORT", "ANYU_CLOUD"):
    os.environ.pop(_k, None)

import auth          # noqa: E402
import config        # noqa: E402
import db            # noqa: E402
import notify_tasks  # noqa: E402
import server        # noqa: E402
import service       # noqa: E402
import sms           # noqa: E402
from http.server import ThreadingHTTPServer   # noqa: E402

PWD = "Safety@2026"
PHONE_ELDER = "13900000001"
PHONE_FAMILY = "13900000002"
PHONE_COMMUNITY = "13900000003"

HTTPD = None
BASE = ""


def start_server():
    global HTTPD, BASE
    config.load()
    HTTPD = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    HTTPD.daemon_threads = True
    BASE = "http://127.0.0.1:%d" % HTTPD.server_address[1]
    threading.Thread(target=HTTPD.serve_forever, daemon=True).start()


def stop_server():
    global HTTPD
    if HTTPD:
        HTTPD.shutdown()
        HTTPD.server_close()
        HTTPD = None


def cleanup():
    shutil.rmtree(TMP, ignore_errors=True)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.raw_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect())
        self.user = None

    def _do(self, opener, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
        try:
            with opener.open(req, timeout=25) as r:
                raw = r.read()
                return r.status, raw
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def call(self, method, path, body=None):
        code, raw = self._do(self.raw_opener, method, path, body)
        try:
            return code, json.loads(raw.decode("utf-8"))
        except Exception:
            return code, raw.decode("utf-8", "replace")

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None):
        return self.call("POST", path, body if body is not None else {})

    def login(self, phone, pwd=PWD):
        st, js = self.post("/api/auth/login", {"phone": phone, "password": pwd})
        assert st == 200, "login failed %s -> %s %s" % (phone, st, js)
        self.user = js["user"]
        return self


def init_system():
    c = Client()
    st, js = c.post("/api/setup", {
        "elder": {"name": "安全测试老人", "display": "测试老人", "age": 80},
        "elder_login": {"phone": PHONE_ELDER, "password": PWD},
        "family": {"name": "测试家属", "phone": PHONE_FAMILY, "password": PWD, "relation": "子女"},
        "community": {"name": "测试社区", "phone": PHONE_COMMUNITY, "password": PWD},
        "meds": [{"name": "测试药A", "time": "00:01", "dose": "1 片"}],
    })
    assert st == 200, js
    return js["elder_id"]


def new_captcha(c):
    st, js = c.get("/api/captcha")
    assert st == 200 and js.get("token"), js
    chars = re.findall(r">([0-9A-Z])</text>", js["svg"])
    assert len(chars) == 4, "验证码解析失败"
    return js["token"], "".join(chars)


def wait_tasks(alert_id, timeout=5.0):
    """反复推进到期任务，直到该工单没有 pending 或在超时内退出。"""
    end = time.time() + timeout
    while time.time() < end:
        notify_tasks.process_due(alert_id=alert_id)
        rows = notify_tasks.rows(alert_id)
        if rows and all(r["status"] != "pending" for r in rows):
            return rows
        time.sleep(0.05)
    return notify_tasks.rows(alert_id)
