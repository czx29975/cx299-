# -*- coding: utf-8 -*-
"""M2 起的安全/可靠性回归测试（独立临时库，真实 HTTP 服务）。

运行：python tests/test_safety.py -v
"""
import io
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _util as U          # noqa: E402
from datetime import timedelta  # noqa: E402

import db                  # noqa: E402
import jobs                # noqa: E402
import notify_tasks        # noqa: E402
import service             # noqa: E402
import sms                 # noqa: E402
from _util import Client, PHONE_COMMUNITY, PHONE_ELDER, PHONE_FAMILY, PWD   # noqa: E402


def setUpModule():
    U.start_server()


def tearDownModule():
    U.stop_server()
    U.cleanup()


class SafetyFlow(unittest.TestCase):

    eid = None
    elder = None
    family = None
    community = None

    @classmethod
    def setUpClass(cls):
        cls.eid = U.init_system()
        cls.elder = Client().login(PHONE_ELDER)
        cls.family = Client().login(PHONE_FAMILY)
        cls.community = Client().login(PHONE_COMMUNITY)

    def new_elder(self, tag, phone_family):
        """社区建一位新老人 + 一个家属账号，返回 (elder_id, family_client)。"""
        c = self.community
        st, js = c.post("/api/elders", {"elder": {"name": "测试老人" + tag, "display": "老人" + tag}})
        self.assertEqual(st, 200, js)
        eid = js["elder_id"]
        st, js = c.post("/api/users", {"role": "family", "name": "家属" + tag,
                                       "phone": phone_family, "password": PWD, "elder_id": eid})
        self.assertEqual(st, 200, js)
        return eid, Client().login(phone_family)

    def elder_client(self, eid, phone):
        st, js = self.community.post("/api/users", {"role": "elder", "name": "老人" + phone[-2:],
                                                    "phone": phone, "password": PWD, "elder_id": eid})
        self.assertEqual(st, 200, js)
        return Client().login(phone)

    # ================= M2：SOS 状态机与持久化通知 =================

    def test_10_sos_creates_alert_and_persistent_tasks(self):
        before = db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=?", (self.eid,))["n"]
        st, js = self.elder.post("/api/sos", {"reason": "测试：胸口疼"})
        self.assertEqual(st, 200, js)
        self.assertFalse(js["deduplicated"])
        self.assertEqual(js["tasks_created"], 4)
        aid = js["alert_id"]
        self.__class__.aid = aid

        rows = U.wait_tasks(aid)
        by = {(t["audience"], t["channel"]): t for t in rows}
        self.assertEqual(set(by), {("family", "inapp"), ("family", "sms"),
                                   ("community", "inapp"), ("community", "wecom")})
        # 系统内两条真的写入成功；短信/企微未配置 -> skipped 且写明未发送
        self.assertEqual(by[("family", "inapp")]["status"], "delivered")
        self.assertEqual(by[("community", "inapp")]["status"], "delivered")
        self.assertEqual(by[("family", "sms")]["status"], "skipped")
        self.assertIn("未配置", by[("family", "sms")]["last_error"])
        self.assertEqual(by[("community", "wecom")]["status"], "skipped")
        self.assertIn("未配置", by[("community", "wecom")]["last_error"])

        # 工单仍待处理，绝不因为"任务跑完了"就自动变成已处理/已接单
        st, js = self.elder.get("/api/alerts/%d" % aid)
        self.assertEqual(st, 200)
        a = js["alert"]
        self.assertEqual(a["status"], "pending")
        self.assertIsNone(a["accepted_at"])
        self.assertEqual(a["delivery"]["counts"]["delivered"], 2)
        self.assertEqual(a["delivery"]["counts"]["skipped"], 2)
        self.assertIn("不代表已有人接单", a["delivery"]["note"])
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=?", (self.eid,))["n"], before + 1)

    def test_11_duplicate_sos_deduped(self):
        aid = self.aid
        rows_before = notify_tasks.rows(aid)
        st, js = self.elder.post("/api/sos", {"reason": "测试：又按了一次"})
        self.assertEqual(st, 200, js)
        self.assertTrue(js["deduplicated"])
        self.assertEqual(js["alert_id"], aid)
        self.assertEqual(js["tasks_created"], 0)
        self.assertEqual(len(notify_tasks.rows(aid)), len(rows_before))
        evs = db.q("SELECT text FROM alert_events WHERE alert_id=? ORDER BY id", (aid,))
        self.assertTrue(any("重复求助" in e["text"] for e in evs))
        # 仍只有一张未结案 SOS
        n = db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND level='sos'"
                  " AND status IN ('pending','accepted','arrived')", (self.eid,))["n"]
        self.assertEqual(n, 1)

    def test_12_failed_notification_retries_then_fails_with_reason(self):
        eid, fam = self.new_elder("B", "13900000011")
        # 配一个指向死端口的自定义短信网关，让"发送"真实失败（不是 mock）
        old = sms.config()
        sms.set_config({"provider": "custom", "custom_url": "http://127.0.0.1:1/sms", "custom_token": ""})
        try:
            self.assertTrue(sms.provider_ready())
            st, js = fam.post("/api/sos", {"reason": "测试：重试"})
            self.assertEqual(st, 200, js)
            aid = js["alert_id"]
            t = [r for r in notify_tasks.rows(aid) if r["channel"] == "sms"][0]
            self.assertEqual(t["status"], "pending")
            # 第一次尝试：失败但未到上限 -> 仍是 pending，带原因与下次重试时间
            notify_tasks.process_due(alert_id=aid)
            t1 = db.q1("SELECT * FROM notify_tasks WHERE id=?", (t["id"],))
            self.assertEqual(t1["status"], "pending")
            self.assertEqual(t1["attempts"], 1)
            self.assertTrue(t1["last_error"])
            self.assertTrue(t1["next_attempt_at"])
            # 把重试时间拨到现在之前，第二次尝试 -> 达到上限 -> failed 且有原因
            db.ex("UPDATE notify_tasks SET next_attempt_at=? WHERE id=?",
                  ("2000-01-01T00:00:00Z", t["id"]))
            notify_tasks.process_due(alert_id=aid)
            t2 = db.q1("SELECT * FROM notify_tasks WHERE id=?", (t["id"],))
            self.assertEqual(t2["status"], "failed")
            self.assertEqual(t2["attempts"], 2)
            self.assertTrue(t2["last_error"])
            self.assertIsNone(t2["next_attempt_at"])
        finally:
            sms.set_config({"provider": "", "custom_url": "", "custom_token": ""})
            self.assertEqual(sms.status()["mode"], "console", old)

    def test_13_transaction_failure_leaves_no_partial_rows(self):
        eid, fam = self.new_elder("C", "13900000012")
        before = (db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=?", (eid,))["n"],
                  db.q1("SELECT COUNT(*) n FROM alert_events e JOIN alerts a ON a.id=e.alert_id"
                        " WHERE a.elder_id=?", (eid,))["n"],
                  db.q1("SELECT COUNT(*) n FROM notify_tasks WHERE elder_id=?", (eid,))["n"])
        # 故障注入：让任务规格里出现数据库 CHECK 不允许的通道，插入任务时失败
        with mock.patch.object(notify_tasks, "default_specs", return_value=[("family", "pager")]):
            with self.assertRaises(Exception):
                service.create_sos(eid, "紧急求助：事务失败测试", source="test")
        after = (db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=?", (eid,))["n"],
                 db.q1("SELECT COUNT(*) n FROM alert_events e JOIN alerts a ON a.id=e.alert_id"
                       " WHERE a.elder_id=?", (eid,))["n"],
                 db.q1("SELECT COUNT(*) n FROM notify_tasks WHERE elder_id=?", (eid,))["n"])
        self.assertEqual(before, after, "事务失败后不允许留下工单/事件/任务半成品")

        # 故障移除后恢复正常
        r = service.create_sos(eid, "紧急求助：恢复后", source="test")
        self.assertTrue(r["ok"])
        self.assertEqual(r["tasks_created"], 4)

    def test_14_restart_recovery_processes_pending_tasks(self):
        eid, fam = self.new_elder("D", "13900000013")
        # 直接落库、不触发异步处理，模拟"刚提交事务服务就重启了"
        r = service.create_sos(eid, "紧急求助：重启恢复", source="test")
        aid = r["alert_id"]
        pending = [t for t in notify_tasks.rows(aid) if t["status"] == "pending"]
        self.assertEqual(len(pending), 4)
        # 新进程没有任何内存状态，只靠库里的 pending 行继续（jobs 循环调用的就是 process_due）
        notify_tasks.process_due(alert_id=aid)
        statuses = sorted((t["audience"], t["channel"], t["status"]) for t in notify_tasks.rows(aid))
        self.assertEqual(statuses, sorted([
            ("family", "inapp", "delivered"), ("community", "inapp", "delivered"),
            ("family", "sms", "skipped"), ("community", "wecom", "skipped")]))

    def test_15_family_and_community_tasks_recorded_separately(self):
        aid = self.aid
        # 家属侧只看到家庭受众的任务；社区侧只看到社区受众的
        st, js = self.family.get("/api/alerts/%d" % aid)
        self.assertEqual(st, 200)
        fam_aud = {t["audience"] for t in js["alert"]["delivery"]["items"]}
        self.assertIn("family", fam_aud)
        st, js = self.community.get("/api/alerts/%d" % aid)
        self.assertEqual(st, 200)
        rows = js["alert"]["delivery"]["items"]
        self.assertEqual(len([t for t in rows if t["audience"] == "family"]), 2)
        self.assertEqual(len([t for t in rows if t["audience"] == "community"]), 2)
        # 去重唯一键约束存在：同一 alert/audience/channel 再插一行必须被数据库拒绝
        dup_key = "alert:%d:family:inapp" % aid
        with self.assertRaises(Exception):
            with db.conn() as c:
                c.execute("INSERT INTO notify_tasks(alert_id,elder_id,audience,channel,status,"
                          "attempts,max_attempts,dedupe_key,created_at,updated_at)"
                          " VALUES(?,?,?,?, 'pending',0,2,?,?,?)",
                          (aid, self.eid, "family", "inapp", dup_key,
                           "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))

    # ================= M3：ACK 与升级 =================

    def test_20_ack_family_and_community_recorded(self):
        eid, fam = self.new_elder("E1", "13900000021")
        st, js = fam.post("/api/sos", {"reason": "测试：ACK 记录"})
        aid = js["alert_id"]

        st, js = fam.post("/api/alerts/%d/ack" % aid, {"note": "家属已看到"})
        self.assertEqual(st, 200, js)
        self.assertFalse(js["already"])
        ack = js["ack"]
        self.assertEqual(ack["audience"], "family")
        self.assertEqual(ack["role"], "family")
        self.assertEqual(ack["user_id"], fam.user["id"])
        self.assertTrue(ack["acked_at"].endswith("Z") and len(ack["acked_at"]) == 20)

        st, js = self.community.post("/api/alerts/%d/ack" % aid, {"note": "社区值守已看到"})
        self.assertEqual(st, 200, js)
        self.assertFalse(js["already"])
        self.assertEqual(js["ack"]["audience"], "community")

        st, js = fam.get("/api/alerts/%d" % aid)
        a = js["alert"]
        self.assertEqual(len(a["acks"]), 2)
        self.assertEqual([x["audience"] for x in a["acks"]], ["family", "community"])
        # ACK 不是接单：工单状态仍是 pending，没有 accepted_at
        self.assertEqual(a["status"], "pending")
        self.assertIsNone(a["accepted_at"])
        self.assertTrue(a["ack_at"])
        self.assertEqual(a["ack_by_role"], "family")
        self.__class__.ack_aid = aid

    def test_21_duplicate_ack_does_not_overwrite(self):
        aid = self.ack_aid
        fam = Client().login("13900000021")
        first = db.q1("SELECT * FROM alert_acks WHERE alert_id=? AND audience='family'", (aid,))
        st, js = fam.post("/api/alerts/%d/ack" % aid, {"note": "又点了一次"})
        self.assertEqual(st, 200)
        self.assertTrue(js["already"])
        row = db.q1("SELECT * FROM alert_acks WHERE alert_id=? AND audience='family'", (aid,))
        self.assertEqual(row["id"], first["id"])
        self.assertEqual(row["acked_at"], first["acked_at"])
        self.assertEqual(row["user_id"], first["user_id"])
        self.assertEqual(row["note"], first["note"])

        # 同一老人的第二个家属账号再点，也不能覆盖第一个人
        eid = first_elder = db.q1("SELECT elder_id FROM alerts WHERE id=?", (aid,))["elder_id"]
        st, js = self.community.post("/api/users", {"role": "family", "name": "第二家属",
                                                    "phone": "13900000022", "password": PWD,
                                                    "elder_id": eid})
        self.assertEqual(st, 200, js)
        fam2 = Client().login("13900000022")
        st, js = fam2.post("/api/alerts/%d/ack" % aid, {"note": "我是第二个人"})
        self.assertEqual(st, 200)
        self.assertTrue(js["already"])
        rows = db.q("SELECT * FROM alert_acks WHERE alert_id=? AND audience='family'", (aid,))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["user_id"], first["user_id"])

    def test_22_concurrent_ack_only_one_wins(self):
        eid, fam = self.new_elder("E2", "13900000024")
        st, js = fam.post("/api/sos", {"reason": "测试：并发 ACK"})
        aid = js["alert_id"]
        st, js = self.community.post("/api/users", {"role": "community", "name": "第二社区",
                                                    "phone": "13900000023", "password": PWD})
        self.assertEqual(st, 200, js)
        c2 = Client().login("13900000023")

        results = []
        barrier = threading.Barrier(2)

        def ack(client):
            barrier.wait()
            results.append(client.post("/api/alerts/%d/ack" % aid, {"note": "并发"}))

        ts = [threading.Thread(target=ack, args=(c,)) for c in (self.community, c2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(results), 2)
        self.assertTrue(all(st == 200 for st, _ in results), results)
        outs = [js for _, js in results]
        self.assertEqual(len([o for o in outs if not o["already"]]), 1, outs)
        rows = db.q("SELECT * FROM alert_acks WHERE alert_id=? AND audience='community'", (aid,))
        self.assertEqual(len(rows), 1)

    def test_23_close_requires_result_and_ack_after_close_rejected(self):
        eid, fam = self.new_elder("E3", "13900000025")
        st, js = fam.post("/api/sos", {"reason": "测试：结案"})
        aid = js["alert_id"]

        st, js = fam.post("/api/alerts/%d/close" % aid, {})
        self.assertEqual(st, 400, js)
        st, js = fam.post("/api/alerts/%d/close" % aid, {"result": "   "})
        self.assertEqual(st, 400, js)
        self.assertEqual(db.q1("SELECT status FROM alerts WHERE id=?", (aid,))["status"], "pending")

        st, js = fam.post("/api/alerts/%d/close" % aid, {"result": "家属已到现场，老人无外伤，陪同观察"})
        self.assertEqual(st, 200, js)
        st, js = fam.get("/api/alerts/%d" % aid)
        a = js["alert"]
        self.assertEqual(a["status"], "closed")
        self.assertTrue(a["closed_at"])
        self.assertIn("家属已到现场", a["close_result"])

        # 已结案再 ACK：拒绝，且不产生 ACK 行
        st, js = fam.post("/api/alerts/%d/ack" % aid, {"note": "迟到的确认"})
        self.assertEqual(st, 400, js)
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alert_acks WHERE alert_id=?", (aid,))["n"], 0)
        # 已结案再结案：拒绝
        st, js = fam.post("/api/alerts/%d/close" % aid, {"result": "重复结案"})
        self.assertEqual(st, 400, js)

    def test_24_ack_timeout_marks_pending_upgrade_without_claiming_notified(self):
        eid, fam = self.new_elder("E4", "13900000026")
        st, js = fam.post("/api/sos", {"reason": "测试：超时"})
        aid = js["alert_id"]
        old = (db.now_dt() - timedelta(seconds=300)).strftime("%Y-%m-%d %H:%M:%S")
        db.ex("UPDATE alerts SET raised_at=? WHERE id=?", (old, aid))

        jobs.scan_ack_timeouts()
        a = db.q1("SELECT * FROM alerts WHERE id=?", (aid,))
        self.assertEqual(a["escalation_state"], "timeout_unacked")
        self.assertTrue(a["escalated_at"] and a["escalated_at"].endswith("Z"))
        self.assertEqual(a["status"], "pending")        # 没有因为超时变成已处理
        self.assertIsNone(a["ack_at"])
        evs = " | ".join(e["text"] for e in db.q("SELECT text FROM alert_events WHERE alert_id=?", (aid,)))
        self.assertIn("待升级", evs)
        self.assertIn("尚未联系到任何人", evs)
        self.assertNotIn("已通知到", evs)
        self.assertNotIn("已联系到人", evs)
        # 重复扫描不重复写事件
        n1 = db.q1("SELECT COUNT(*) n FROM alert_events WHERE alert_id=?", (aid,))["n"]
        jobs.scan_ack_timeouts()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alert_events WHERE alert_id=?", (aid,))["n"], n1)

    def test_25_acked_alert_is_not_marked_timeout(self):
        eid, fam = self.new_elder("E5", "13900000027")
        st, js = fam.post("/api/sos", {"reason": "测试：先 ACK 再超时"})
        aid = js["alert_id"]
        st, js = fam.post("/api/alerts/%d/ack" % aid, {})
        self.assertEqual(st, 200)
        old = (db.now_dt() - timedelta(seconds=300)).strftime("%Y-%m-%d %H:%M:%S")
        db.ex("UPDATE alerts SET raised_at=? WHERE id=?", (old, aid))
        jobs.scan_ack_timeouts()
        a = db.q1("SELECT * FROM alerts WHERE id=?", (aid,))
        self.assertIsNone(a["escalation_state"])

    def test_26_ack_unauthorized_rejected(self):
        aid = self.ack_aid
        st, js = self.elder.post("/api/alerts/%d/ack" % aid, {})
        self.assertEqual(st, 403, js)
        st, js = Client().post("/api/alerts/%d/ack" % aid, {})
        self.assertEqual(st, 401, js)
        # 别家老人的家属
        eid, fam = self.new_elder("E6", "13900000028")
        st, js = fam.post("/api/alerts/%d/ack" % aid, {})
        self.assertEqual(st, 404, js)
        # 不存在的工单
        st, js = self.community.post("/api/alerts/99999/ack", {})
        self.assertEqual(st, 404, js)

    # ================= M4：能力状态、断网提示、文案真实性 =================

    def test_30_capabilities_endpoint_reports_unavailable_channels(self):
        for cl in (self.elder, self.family, self.community):
            st, js = cl.get("/api/capabilities")
            self.assertEqual(st, 200, js)
            ch = js["channels"]
            self.assertTrue(ch["inapp"]["available"])
            for k in ("sms", "voice", "wecom"):
                self.assertFalse(ch[k]["available"], "%s 未配置却被报告为可用" % k)
            self.assertEqual(js["delivery_mode"], "inapp_only")
            self.assertIn("未配置", js["notice"])
            self.assertIn("不会自动发送短信或拨打电话", js["notice"])

    def test_31_sos_delivery_is_inapp_only_and_has_no_false_claims(self):
        eid, fam = self.new_elder("E7", "13900000031")
        st, js = fam.post("/api/sos", {"reason": "测试：能力边界"})
        self.assertEqual(st, 200, js)
        aid = js["alert_id"]
        # 刚返回时可能仍是 pending，等任务跑完再看
        U.wait_tasks(aid)
        st, js = fam.get("/api/alerts/%d" % aid)
        self.assertEqual(st, 200)
        d = js["alert"]["delivery"]
        self.assertEqual(d["counts"]["delivered"], 2)     # 只有系统内两条
        self.assertEqual(d["counts"]["skipped"], 2)       # 短信、企微都没发
        self.assertFalse(d["channels"]["sms"])
        self.assertFalse(d["channels"]["voice"])
        self.assertFalse(d["channels"]["wecom"])
        dump = str(js)
        for bad in ("已通知家属", "已经通知", "已送达", "自动通知社区值班"):
            self.assertNotIn(bad, dump)
        # 前端文案：老人端必须显式处理断网、失败，且不再声称已通知到人
        elder_js = U.os.path.join(U.APP, "web", "assets", "elder.js")
        src = io.open(elder_js, encoding="utf-8").read()
        self.assertIn("navigator.onLine", src)
        self.assertIn("没发出去", src)
        for bad in ("家人和社区值班都收到了", "已经在叫人", "立刻通知家人", "都收到了"):
            self.assertNotIn(bad, src)

    def test_32_ai_replies_grounded_in_database_state(self):
        eid, fam = self.new_elder("E8", "13900000032")
        elder = fam  # 用家属账号也可调 /api/chat? 仅elder角色可调，这里直接建老人账号
        st, js = self.community.post("/api/users", {"role": "elder", "name": "E8老人",
                                                    "phone": "13900000033", "password": PWD,
                                                    "elder_id": eid})
        self.assertEqual(st, 200, js)
        elder = Client().login("13900000033")
        st, js = elder.post("/api/chat", {"text": "我胸口疼"})
        self.assertEqual(st, 200, js)
        self.assertEqual(js.get("flash"), "sos", js)
        reply = js["reply"]
        self.assertNotIn("叫人来", reply)
        self.assertIn("还没接通", reply)
        # 回复对应的是数据库里真实新建的工单
        aid = js["action"]["alert_id"]
        self.assertTrue(db.q1("SELECT id FROM alerts WHERE id=? AND elder_id=?", (aid, eid)))

        st, js = elder.post("/api/chat", {"text": "我头疼"})
        self.assertEqual(st, 200, js)
        self.assertIn("家属打开页面能看到", js["reply"])
        self.assertNotIn("已经告诉", js["reply"])
        self.assertTrue(db.q1("SELECT id FROM symptoms WHERE elder_id=?", (eid,)))

    def test_33_no_unfounded_claim_strings_in_app_code(self):
        banned = ["已通知家属", "自动通知社区值班与家属", "家人和社区值班都收到了",
                  "已经在叫人", "立刻通知家人", "已通知到家属", "已有人接单"]
        hits = []
        for base, dirs, names in U.os.walk(U.APP):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "certs", "data")]
            for n in names:
                if not n.endswith((".py", ".js", ".html")):
                    continue
                p = U.os.path.join(base, n)
                txt = io.open(p, encoding="utf-8", errors="replace").read()
                for line in txt.splitlines():
                    neg = any(x in line for x in ("不代表", "不等于", "不表示", "并非", "不要", "不宣称"))
                    for b in banned:
                        if b in line and not neg:
                            hits.append("%s: %s" % (p, b))
        self.assertEqual(hits, [], "发现无依据的已通知/已有人接单文案")

    # ================= M5：操作审计 =================

    def _audit(self, eid):
        st, js = self.community.get("/api/console/audit?elder_id=%d&limit=300" % eid)
        self.assertEqual(st, 200, js)
        return js["items"]

    def test_40_audit_records_lifecycle_without_sensitive_data(self):
        eid, fam = self.new_elder("A9", "13900000041")
        st, js = fam.post("/api/sos", {"reason": "测试：隐私症状胸痛"})
        aid = js["alert_id"]
        U.wait_tasks(aid)
        st, _ = fam.post("/api/alerts/%d/ack" % aid, {"note": "家属已看到"})
        self.assertEqual(st, 200)
        st, _ = self.community.post("/api/alerts/%d/ack" % aid, {})
        self.assertEqual(st, 200)
        st, js = fam.post("/api/alerts/%d/close" % aid, {"result": "已电话联系，老人自述无外伤"})
        self.assertEqual(st, 200, js)

        items = self._audit(eid)
        acts = [a["action"] for a in items]
        for need in ("sos.create", "notify.delivered", "notify.skipped", "ack.create", "alert.close"):
            self.assertIn(need, acts)
        self.assertGreaterEqual(acts.count("notify.delivered"), 2)
        self.assertGreaterEqual(acts.count("notify.skipped"), 2)
        by = {}
        for a in items:
            by.setdefault(a["action"], []).append(a)
            self.assertTrue(a["at"].endswith("Z"), a["at"])
            self.assertTrue(a["actor_name"])
            self.assertTrue(a["actor_role"])
            self.assertEqual(a["target_type"], "alert")
        self.assertEqual(by["sos.create"][0]["actor_role"], "system")
        self.assertEqual({x["actor_role"] for x in by["ack.create"]}, {"family", "community"})
        self.assertEqual(by["alert.close"][0]["actor_name"], "家属A9")
        self.assertEqual(by["alert.close"][0]["result"], "ok")

        dump = str(items)
        for secret in ("13900000041", "密码", "验证码", "sharecode", "胸痛", "无外伤"):
            self.assertNotIn(secret, dump, "审计里出现了不该记录的内容: %s" % secret)

        # 按 action 过滤
        st, js = self.community.get("/api/console/audit?elder_id=%d&action=ack.create" % eid)
        self.assertEqual(st, 200)
        self.assertTrue(js["items"])
        self.assertTrue(all(x["action"] == "ack.create" for x in js["items"]))
        self.assertTrue(all(x["at_local"] for x in js["items"]))

    def test_41_audit_access_requires_community_role(self):
        st, js = self.elder.get("/api/console/audit")
        self.assertEqual(st, 403, js)
        st, js = self.family.get("/api/console/audit")
        self.assertEqual(st, 403, js)
        st, js = Client().get("/api/console/audit")
        self.assertEqual(st, 401, js)
        st, js = self.community.get("/api/console/audit?limit=5")
        self.assertEqual(st, 200)
        self.assertLessEqual(len(js["items"]), 5)

    def test_42_audit_records_duplicate_sos_and_escalation(self):
        eid, fam = self.new_elder("A10", "13900000042")
        st, js = fam.post("/api/sos", {"reason": "测试：重复审计"})
        aid = js["alert_id"]
        st, js = fam.post("/api/sos", {"reason": "测试：重复审计2"})
        self.assertTrue(js["deduplicated"])
        items = self._audit(eid)
        dup = [a for a in items if a["action"] == "sos.duplicate"]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0]["target_id"], aid)
        self.assertEqual(dup[0]["result"], "merged")

        eid2, fam2 = self.new_elder("A11", "13900000043")
        st, js = fam2.post("/api/sos", {"reason": "测试：升级审计"})
        aid2 = js["alert_id"]
        old = (db.now_dt() - timedelta(seconds=300)).strftime("%Y-%m-%d %H:%M:%S")
        db.ex("UPDATE alerts SET raised_at=? WHERE id=?", (old, aid2))
        jobs.scan_ack_timeouts()
        items2 = self._audit(eid2)
        esc = [a for a in items2 if a["action"] == "escalation.timeout"]
        self.assertEqual(len(esc), 1)
        self.assertEqual(esc[0]["target_id"], aid2)
        self.assertEqual(esc[0]["result"], "marked")
        self.assertIn("only_marked=1", esc[0]["detail"])
        self.assertNotIn("已通知到", str(items2))

    # ================= M7：平安签到与守护模式 =================

    def test_50_checkin_via_voice_and_button(self):
        eid, fam = self.new_elder("C1", "13900006051")
        self.__class__.c1_eid = eid
        elder = self.elder_client(eid, "13900006052")

        st, js = elder.post("/api/chat", {"text": "我很好"})
        self.assertEqual(st, 200, js)
        self.assertEqual(js["action"]["kind"], "checkin", js)
        self.assertIn("我记下了", js["reply"])
        row = db.q1("SELECT * FROM checkins WHERE elder_id=? ORDER BY id DESC LIMIT 1", (eid,))
        self.assertEqual(row["source"], "voice")
        self.assertRegex(row["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

        st, js = elder.post("/api/checkin", {"source": "button"})
        self.assertEqual(st, 200, js)
        self.assertTrue(js["status"]["checked_in_today"])
        self.assertEqual(js["status"]["state"], "done")
        self.assertIn("已收到", js["status"]["message"])
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM checkins WHERE elder_id=?", (eid,))["n"], 2)

        st, js = fam.get("/api/checkin/status")
        self.assertEqual(st, 200, js)
        self.assertTrue(js["checked_in_today"])
        self.assertRegex(js["last_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        # 家属不能替老人签到
        st, js = fam.post("/api/checkin", {})
        self.assertEqual(st, 403, js)
        # 老人端页面有「我很好」一键签到，且 SOS 按钮不再承诺"通知家人和社区"
        html = io.open(U.os.path.join(U.APP, "web", "elder.html"), encoding="utf-8").read()
        self.assertIn('id="checkinBtn"', html)
        self.assertIn("我很好 · 签到", html)
        self.assertNotIn("3 秒后通知家人和社区", html)

    def test_51_checkin_schedule_and_missed_notice_wording(self):
        eid, fam = self.new_elder("C2", "13900006053")
        elder = self.elder_client(eid, "13900006054")
        st, js = fam.post("/api/checkin/schedule", {"time": "25:99", "enabled": True})
        self.assertEqual(st, 400, js)
        st, js = fam.post("/api/checkin/schedule", {"time": "00:01", "enabled": True})
        self.assertEqual(st, 200, js)
        ci = js["checkin"]
        self.assertTrue(ci["enabled"])
        self.assertEqual(ci["time"], "00:01")
        self.assertFalse(ci["checked_in_today"])
        self.assertEqual(ci["state"], "missing")
        self.assertIn("未确认安全", ci["message"])
        self.assertIn("不等于发生危险", ci["message"])

        jobs.scan_checkin()
        rows = db.q("SELECT * FROM alerts WHERE elder_id=? AND source='checkin'", (eid,))
        self.assertEqual(len(rows), 1)
        a = rows[0]
        self.assertEqual(a["level"], "warn")
        self.assertIn("今日尚未签到确认", a["title"])
        self.assertIn("未确认安全", a["detail"])
        self.assertIn("不等于发生危险", a["detail"])
        self.assertEqual(a["status"], "pending")
        jobs.scan_checkin()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND source='checkin'",
                               (eid,))["n"], 1, "同一天不重复建签到提醒")

        st, js = elder.post("/api/checkin", {"source": "button"})
        self.assertEqual(st, 200, js)
        self.assertTrue(js["status"]["checked_in_today"])

        # 已经签到的老人不会收到提醒
        eid2, fam2 = self.new_elder("C3", "13900006055")
        elder2 = self.elder_client(eid2, "13900006056")
        fam2.post("/api/checkin/schedule", {"time": "00:01", "enabled": True})
        elder2.post("/api/checkin", {"source": "voice"})
        jobs.scan_checkin()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND source='checkin'",
                               (eid2,))["n"], 0)

    def test_52_guard_mode_pauses_silent_detection_but_not_sos(self):
        eid, fam = self.new_elder("C4", "13900006057")
        self.__class__.c4_eid = eid
        st, js = fam.post("/api/meds", {"name": "测试药C4", "time": "00:01", "dose": "1 片"})
        self.assertEqual(st, 200, js)

        # 非法模式
        st, js = fam.post("/api/guard/mode", {"mode": "sleeping"})
        self.assertEqual(st, 400, js)

        st, js = fam.post("/api/guard/mode", {"mode": "hospital", "note": "住院隐私诊断内容XYZ"})
        self.assertEqual(st, 200, js)
        self.assertEqual(js["guard_mode"]["mode"], "hospital")
        self.assertTrue(js["guard_mode"]["silent_detection_paused"])
        self.assertIn("SOS", js["quiet"])

        # 住院期间：用药超时扫描不误报
        jobs.scan_meds()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND source='med'",
                               (eid,))["n"], 0)
        # 但 SOS 不受守护模式影响，照样建单
        st, js = fam.post("/api/sos", {"reason": "测试：住院期间求助"})
        self.assertEqual(st, 200, js)
        self.assertFalse(js["deduplicated"])
        self.assertTrue(db.q1("SELECT id FROM alerts WHERE id=? AND level='sos'", (js["alert_id"],)))

        # 恢复正常后，用药超时提醒照常工作（证明前面的"不报"是模式生效，不是功能坏了）
        st, js = fam.post("/api/guard/mode", {"mode": "normal"})
        self.assertEqual(st, 200, js)
        jobs.scan_meds()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND source='med'",
                               (eid,))["n"], 1)

        # 外出期间不建签到提醒；恢复 normal 后补建
        eid2, fam2 = self.new_elder("C5", "13900006058")
        fam2.post("/api/checkin/schedule", {"time": "00:01", "enabled": True})
        st, js = fam2.post("/api/guard/mode", {"mode": "away"})
        self.assertEqual(st, 200, js)
        jobs.scan_checkin()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND source='checkin'",
                               (eid2,))["n"], 0)
        fam2.post("/api/guard/mode", {"mode": "normal"})
        jobs.scan_checkin()
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM alerts WHERE elder_id=? AND source='checkin'",
                               (eid2,))["n"], 1)

    def test_53_guard_auth_and_audit_without_private_note(self):
        eid = self.c4_eid
        eid_other, fam_other = self.new_elder("C6", "13900006059")
        # 别家家属不能查看/设置
        st, js = fam_other.get("/api/checkin/status?elder_id=%d" % eid)
        self.assertEqual(st, 403, js)
        st, js = fam_other.post("/api/guard/mode", {"elder_id": eid, "mode": "paused"})
        self.assertEqual(st, 403, js)
        st, js = fam_other.get("/api/guard/mode?elder_id=%d" % eid)
        self.assertEqual(st, 403, js)
        # 老人本人不能自己改守护模式
        elder = self.elder_client(eid_other, "13900006060")
        st, js = elder.post("/api/guard/mode", {"mode": "paused"})
        self.assertEqual(st, 403, js)
        # 匿名
        st, js = Client().get("/api/checkin/status")
        self.assertEqual(st, 401, js)
        # 社区可查
        st, js = self.community.get("/api/guard/mode?elder_id=%d" % eid)
        self.assertEqual(st, 200, js)
        self.assertEqual(js["guard_mode"]["mode"], "normal")

        # 审计：有 guard_mode.change，且不含住院备注原文
        st, js = self.community.get("/api/console/audit?elder_id=%d&action=guard_mode.change" % eid)
        self.assertEqual(st, 200, js)
        changes = js["items"]
        self.assertGreaterEqual(len(changes), 2)
        self.assertTrue(all("from=" in (c["detail"] or "") and "to=" in (c["detail"] or "")
                            for c in changes))
        self.assertNotIn("住院隐私诊断内容XYZ", str(changes))

        # 签到也有审计
        st, js = self.community.get("/api/console/audit?elder_id=%d&action=checkin.create" % self.c1_eid)
        self.assertEqual(st, 200)
        self.assertTrue(js["items"])
        self.assertTrue(all(x["detail"] and "source=" in x["detail"] for x in js["items"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
