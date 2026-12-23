# -*- coding: utf-8 -*-
"""安语 · 冒烟 + 越权回归测试（只用标准库，不碰正式数据库）。

一条命令跑完：
    python tests/test_smoke.py -v

覆盖：
  1) 首次初始化 + 老人/家属/社区三端登录
  2) 短信验证码注册（仅本机回环回显 dev_code）、虚拟号段拦截
  3) 老人对话：确认吃药 / 记血压 / 胸口疼自动建 SOS 工单
  4) 跨老人越权：看/改/关别家工单、别家联系人、别家用药、别家留言 —— 必须 403/404
  5) 未绑定老人的账号不回退到"第一个老人"
  6) 隧道/公网模式禁止回显验证码
  7) 静态文件白名单：_shot.html、*.py、路径穿越一律 404
"""
import http.client
import http.cookiejar
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
APP = os.path.join(PROJ, "app")
sys.path.insert(0, APP)

# 必须在 import config/db 之前把库指到临时文件，绝不碰 app/data/anyu.db
TMP = tempfile.mkdtemp(prefix="anyu-test-")
os.environ["ANYU_DB_PATH"] = os.path.join(TMP, "anyu-test.db")
for _k in ("PORT", "ANYU_CLOUD"):
    os.environ.pop(_k, None)

import auth            # noqa: E402
import config          # noqa: E402
import db              # noqa: E402
import server          # noqa: E402
import sms             # noqa: E402
from http.server import ThreadingHTTPServer   # noqa: E402

PWD = "Test@123456"
PHONE_ELDER_A = "13800000001"
PHONE_FAMILY_A = "13800000002"
PHONE_COMMUNITY_A = "13800000003"
PHONE_FAMILY_B = "13800000011"
PHONE_ELDER_B = "13800000012"
PHONE_VIRTUAL = "17012345678"
PHONE_MACHINE = "14612345678"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    """一个带独立 Cookie 的小客户端，模拟一个浏览器会话。"""

    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.raw_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect())

    def _do(self, opener, method, path, body=None):
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with opener.open(req, timeout=20) as r:
                raw = r.read()
                return r.status, raw, r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def call(self, method, path, body=None):
        """返回 (status, json_or_text)。不跟随 302。"""
        code, raw, _h = self._do(self.raw_opener, method, path, body)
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
        assert st == 200, "登录失败 %s -> %s %s" % (phone, st, js)
        self.user = js["user"]
        return self


_HTTPD = None
BASE = ""


def setUpModule():
    global _HTTPD, BASE
    config.load()
    _HTTPD = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    _HTTPD.daemon_threads = True
    BASE = "http://127.0.0.1:%d" % _HTTPD.server_address[1]
    threading.Thread(target=_HTTPD.serve_forever, daemon=True).start()


def tearDownModule():
    if _HTTPD:
        _HTTPD.shutdown()
        _HTTPD.server_close()
    shutil.rmtree(TMP, ignore_errors=True)


def new_captcha(c):
    """取一张图形验证码，从 SVG 里把 4 个字符读回来（测试专用）。"""
    st, js = c.get("/api/captcha")
    assert st == 200 and js.get("token"), js
    chars = re.findall(r">([0-9A-Z])</text>", js["svg"])
    assert len(chars) == 4, "验证码解析失败: %r" % js["svg"][:200]
    return js["token"], "".join(chars)


def send_code(c, phone, scene="register"):
    tok, ans = new_captcha(c)
    return c.post("/api/auth/sms/send", {"phone": phone, "scene": scene,
                                         "captcha_token": tok, "captcha": ans})


class AnyuTestCase(unittest.TestCase):

    A = {}          # 跨用例共享的测试数据

    # ------------------------------------------------------------------ 1
    def test_01_setup_and_three_role_login(self):
        c = Client(BASE)
        st, js = c.get("/api/setup/status")
        self.assertEqual(st, 200)
        self.assertTrue(js["needs_setup"])

        st, js = c.post("/api/setup", {
            "elder": {"name": "测试老人甲", "display": "甲", "age": 78},
            "elder_login": {"phone": PHONE_ELDER_A, "password": PWD},
            "family": {"name": "家属甲", "phone": PHONE_FAMILY_A, "password": PWD, "relation": "子女"},
            "community": {"name": "社区甲", "phone": PHONE_COMMUNITY_A, "password": PWD},
            "meds": [],
        })
        self.assertEqual(st, 200, js)
        eid_a = js["elder_id"]
        self.assertIsInstance(eid_a, int)

        elder = Client(BASE).login(PHONE_ELDER_A)
        family = Client(BASE).login(PHONE_FAMILY_A)
        community = Client(BASE).login(PHONE_COMMUNITY_A)
        self.assertEqual(elder.user["role"], "elder")
        self.assertEqual(family.user["role"], "family")
        self.assertEqual(community.user["role"], "community")
        self.assertEqual(elder.user["elder_id"], eid_a)
        self.assertEqual(family.user["elder_id"], eid_a)

        # 重复初始化必须被拒
        st, _ = c.post("/api/setup", {"elder": {"name": "x"}})
        self.assertEqual(st, 400)
        self.A["eid_a"] = eid_a

    # ------------------------------------------------------------------ 2
    def test_02_register_second_elder_and_login_elder_b(self):
        # 家属乙用短信验证码自助注册，并新建自己的老人档案
        c = Client(BASE)
        st, js = send_code(c, PHONE_FAMILY_B, "register")
        self.assertEqual(st, 200, js)
        self.assertEqual(js.get("channel"), "console")
        dev = js.get("dev_code")
        self.assertTrue(dev and len(dev) == 6, "本机回环应返回 dev_code: %r" % js)

        st, js = c.post("/api/auth/register", {
            "phone": PHONE_FAMILY_B, "role": "family", "name": "家属乙",
            "password": PWD, "code": dev,
            "elder": {"name": "测试老人乙", "display": "乙", "age": 80},
        })
        self.assertEqual(st, 200, js)
        eid_b = js["elder_id"]
        self.assertNotEqual(eid_b, self.A["eid_a"])
        self.A["eid_b"] = eid_b

        # 社区给乙建一个老人端账号
        community = Client(BASE).login(PHONE_COMMUNITY_A)
        st, js = community.post("/api/users", {
            "role": "elder", "name": "老人乙", "phone": PHONE_ELDER_B,
            "password": PWD, "elder_id": eid_b,
        })
        self.assertEqual(st, 200, js)
        self.assertEqual(Client(BASE).login(PHONE_ELDER_B).user["elder_id"], eid_b)

    # ------------------------------------------------------------------ 3
    def test_03_elder_intents_med_vital_sos(self):
        eid_a = self.A["eid_a"]
        family_a = Client(BASE).login(PHONE_FAMILY_A)

        st, js = family_a.post("/api/meds", {"name": "测试降压药", "dose": "1 片",
                                             "time": "00:01", "meal": "饭后"})
        self.assertEqual(st, 200, js)
        self.A["mid_a"] = js["id"]

        elder_a = Client(BASE).login(PHONE_ELDER_A)

        # 吃药
        st, js = elder_a.post("/api/chat", {"text": "我吃过药了"})
        self.assertEqual(st, 200, js)
        self.assertEqual(js.get("flash"), "med", js)
        self.assertEqual(js["action"]["kind"], "confirm_med")
        self.assertTrue(js["action"]["ok"])

        # 血压
        st, js = elder_a.post("/api/chat", {"text": "血压 135 85"})
        self.assertEqual(st, 200, js)
        self.assertEqual(js.get("flash"), "vital", js)
        v = db.q1("SELECT * FROM vitals WHERE elder_id=? ORDER BY id DESC LIMIT 1", (eid_a,))
        self.assertTrue(v and int(v["sys"]) == 135 and int(v["dia"]) == 85, v)

        # 胸口疼 -> 自动建 SOS 工单，挂在甲名下
        st, js = elder_a.post("/api/chat", {"text": "我胸口疼，喘不上气"})
        self.assertEqual(st, 200, js)
        self.assertEqual(js.get("flash"), "sos", js)
        aid = js["action"]["alert_id"]
        row = db.q1("SELECT * FROM alerts WHERE id=?", (aid,))
        self.assertTrue(row and row["level"] == "sos" and row["elder_id"] == eid_a, row)
        self.A["aid_a"] = aid

        # 老人自己看得到这条待处理工单
        st, js = elder_a.get("/api/alerts?status=open")
        self.assertEqual(st, 200)
        self.assertIn(aid, [x["id"] for x in js["items"]])

    # ------------------------------------------------------------------ 4
    def test_04_cross_elder_isolation(self):
        eid_a, eid_b = self.A["eid_a"], self.A["eid_b"]
        aid_a, mid_a = self.A["aid_a"], self.A["mid_a"]
        family_a = Client(BASE).login(PHONE_FAMILY_A)
        family_b = Client(BASE).login(PHONE_FAMILY_B)
        elder_b = Client(BASE).login(PHONE_ELDER_B)

        # 甲的联系人（用来试越权删改）
        st, js = family_a.get("/api/contacts")
        self.assertEqual(st, 200)
        cid_a = js["items"][0]["id"]
        self.A["cid_a"] = cid_a

        # --- 看别家 ---
        st, js = family_b.get("/api/alerts")
        self.assertEqual(st, 200)
        self.assertNotIn(aid_a, [x["id"] for x in js["items"]])
        self.assertTrue(all(x["elder_id"] == eid_b for x in js["items"]), js["items"])

        st, js = family_b.get("/api/alerts/%d" % aid_a)
        self.assertEqual(st, 404, js)
        st, js = elder_b.get("/api/alerts/%d" % aid_a)
        self.assertEqual(st, 404, js)

        # 用 ?elder_id= 指定别家老人
        st, js = family_b.get("/api/alerts?elder_id=%d" % eid_a)
        self.assertEqual(st, 403, js)
        st, js = family_b.get("/api/contacts?elder_id=%d" % eid_a)
        self.assertEqual(st, 403, js)
        st, js = family_b.get("/api/meds?elder_id=%d" % eid_a)
        self.assertEqual(st, 403, js)
        st, js = family_b.get("/api/messages?elder_id=%d" % eid_a)
        self.assertEqual(st, 403, js)
        st, js = family_b.get("/api/symptoms?elder_id=%d" % eid_a)
        self.assertEqual(st, 403, js)

        # --- 改/关别家 ---
        for action in ("accept", "arrive", "close", "reopen", "note"):
            st, js = family_b.post("/api/alerts/%d/%s" % (aid_a, action), {"note": "越权", "text": "越权"})
            self.assertEqual(st, 404, "%s 应被拒: %s %s" % (action, st, js))
        # 老人角色本身没有结案权限（403）；就算换成家属身份，别家工单也是 404
        st, js = elder_b.post("/api/alerts/%d/close" % aid_a, {})
        self.assertIn(st, (403, 404), js)

        st, js = family_b.post("/api/contacts", {"elder_id": eid_a, "name": "越权联系人",
                                                 "phone": "13900000009", "relation": "朋友"})
        self.assertEqual(st, 403, js)
        st, js = family_b.post("/api/contacts/%d/delete" % cid_a, {})
        self.assertEqual(st, 404, js)
        st, js = family_b.post("/api/contacts/%d/update" % cid_a, {"name": "被改名"})
        self.assertEqual(st, 404, js)

        st, js = family_b.post("/api/meds", {"elder_id": eid_a, "name": "越权药",
                                             "time": "08:00", "dose": "1 片"})
        self.assertEqual(st, 403, js)
        st, js = family_b.post("/api/meds/%d/delete" % mid_a, {})
        self.assertEqual(st, 404, js)
        st, js = family_b.post("/api/meds/%d/update" % mid_a, {"name": "被改名"})
        self.assertEqual(st, 404, js)
        st, js = family_b.post("/api/meds/%d/confirm" % mid_a, {})
        self.assertEqual(st, 404, js)
        st, js = elder_b.post("/api/meds/%d/confirm" % mid_a, {})
        self.assertEqual(st, 404, js)

        st, js = family_b.post("/api/messages", {"elder_id": eid_a, "text": "越权留言"})
        self.assertEqual(st, 403, js)
        st, js = family_b.post("/api/consents", {"elder_id": eid_a, "share_health": 0})
        self.assertEqual(st, 403, js)

        # 别家的留言也不能读 / 改已读
        st, js = family_a.post("/api/messages", {"text": "甲家留言"})
        self.assertEqual(st, 200, js)
        st, js = family_b.get("/api/messages")
        self.assertEqual(st, 200)
        self.assertTrue(all(m["elder_id"] == eid_b for m in js["items"]), js["items"])

        # --- 越权尝试之后，甲的数据必须原封不动 ---
        st, js = family_a.get("/api/alerts/%d" % aid_a)
        self.assertEqual(st, 200, js)
        self.assertEqual(js["alert"]["status"], "pending")
        self.assertEqual(js["alert"]["elder_id"], eid_a)

        st, js = family_a.get("/api/contacts")
        self.assertIn(cid_a, [x["id"] for x in js["items"]])
        self.assertEqual([x for x in js["items"] if x["id"] == cid_a][0]["name"], "家属甲")

        st, js = family_a.get("/api/meds")
        hit = [m for m in js["items"] if m["id"] == mid_a]
        self.assertTrue(hit and hit[0]["name"] == "测试降压药", js["items"])

        # 同一老人自己的家属仍然能操作自己的工单（隔离不能误伤正常流程）
        st, js = family_a.post("/api/alerts/%d/note" % aid_a, {"text": "家属已联系"})
        self.assertEqual(st, 200, js)

        # --- 没有绑定老人的账号：不能回退到第一个老人 ---
        uid = auth.create_user("family", "未绑定乙", "13800000099", PWD, elder_id=None)
        self.A["uid_unbound"] = uid
        unb = Client(BASE).login("13800000099")
        st, js = unb.get("/api/alerts")
        self.assertEqual(st, 403, js)
        st, js = unb.get("/api/contacts")
        self.assertEqual(st, 403, js)
        st, js = unb.get("/api/meds")
        self.assertEqual(st, 403, js)

    # ------------------------------------------------------------------ 5
    def test_05_virtual_and_machine_number_blocked(self):
        c = Client(BASE)
        st, js = send_code(c, PHONE_VIRTUAL)
        self.assertEqual(st, 400, js)
        self.assertIn("虚拟运营商", js["error"])

        st, js = send_code(c, PHONE_MACHINE)
        self.assertEqual(st, 400, js)
        self.assertIn("物联网", js["error"])

        # 已注册的手机号不能重复注册
        st, js = send_code(c, PHONE_ELDER_A)
        self.assertEqual(st, 400, js)
        self.assertIn("已经注册", js["error"])

        # 演示号码规则：尾号全同/顺子号不再按「明显假号」拦截
        for p in ("13800000000", "13811111111", "13812345678"):
            ok, reason, norm = sms.check_phone(p)
            self.assertTrue(ok, "%s 应被允许，却提示：%s" % (p, reason))
            self.assertEqual(norm, p)

    # ------------------------------------------------------------------ 6
    def test_06_dev_code_only_loopback_and_tunnel_forces_public(self):
        # 纯函数层面
        self.assertTrue(sms.dev_code_allowed("127.0.0.1", False))
        self.assertTrue(sms.dev_code_allowed("::1", False))
        self.assertFalse(sms.dev_code_allowed("10.0.0.5", False))
        self.assertFalse(sms.dev_code_allowed("127.0.0.1", True))   # 经代理/隧道转发

        # 本机回环请求：可以拿到 dev_code（本地自测模式）
        c = Client(BASE)
        st, js = send_code(c, "13800000021")
        self.assertEqual(st, 200, js)
        self.assertTrue(js.get("dev_code"))
        self.assertEqual(js.get("channel"), "console")

        # 模拟隧道开启：写入标记后立刻切公网模式，拒绝回显
        with open(sms.TUNNEL_FLAG, "w", encoding="utf-8") as f:
            f.write("test\n")
        try:
            self.assertTrue(sms._public_mode())
            self.assertFalse(sms.dev_code_allowed("127.0.0.1", False))
            st, js = c.get("/api/sms/status")
            self.assertEqual(st, 200)
            self.assertEqual(js["mode"], "none")

            st, js = send_code(c, "13800000022")
            self.assertEqual(st, 400, js)
            self.assertNotIn("dev_code", js)
            self.assertIn("还没接入短信网关", js["error"])
        finally:
            os.remove(sms.TUNNEL_FLAG)
        self.assertFalse(sms._public_mode())

    # ------------------------------------------------------------------ 7
    def test_07_static_whitelist_denies_private_files(self):
        anon = Client(BASE)
        for path in ("/_shot.html", "/_shotc.html", "/assets/_shot.html",
                     "/server.py", "/config.json", "/assets/../server.py",
                     "/%2e%2e/server.py", "/data/anyu.db", "/tests/test_smoke.py"):
            st, _ = anon.get(path)
            self.assertEqual(st, 404, "%s 应该 404，实际 %s" % (path, st))

        st, js = anon.get("/login.html")
        self.assertEqual(st, 200, js)

        # 未登录访问受保护页面 -> 302 去登录页
        st, _ = anon.get("/elder.html")
        self.assertIn(st, (301, 302))

        # 登录后能看到自己的页面和静态资源
        elder = Client(BASE).login(PHONE_ELDER_A)
        st, js = elder.get("/elder.html")
        self.assertEqual(st, 200, js)
        st, js = elder.get("/assets/elder.js")
        self.assertEqual(st, 200)
        st, js = elder.get("/favicon.svg")
        self.assertEqual(st, 200)

        # 家属访问社区页面被 302 送回自己的首页
        family = Client(BASE).login(PHONE_FAMILY_A)
        st, _ = family.get("/console.html")
        self.assertIn(st, (301, 302))


if __name__ == "__main__":
    unittest.main(verbosity=2)
