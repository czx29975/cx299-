# -*- coding: utf-8 -*-
"""M2 起的安全/可靠性回归测试（独立临时库，真实 HTTP 服务）。

运行：python tests/test_safety.py -v
"""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _util as U          # noqa: E402
import db                  # noqa: E402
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
