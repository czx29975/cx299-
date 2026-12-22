# -*- coding: utf-8 -*-
"""M6 Schema 契约测试：字段/枚举/时间格式/迁移幂等/备份回滚（独立临时库）。

运行：python tests/test_schema_contract.py -v
"""
import importlib.util
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _util as U          # noqa: E402
import db                  # noqa: E402
import service             # noqa: E402
import timefmt             # noqa: E402

U.stop_server()            # 本文件不需要 HTTP 服务

_SPEC = importlib.util.spec_from_file_location(
    "migrate_db", os.path.join(U.PROJ, "scripts", "migrate_db.py"))
mig = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mig)

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
LEGACY_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

ENUMS = {
    "users.role": {"elder", "family", "community", "admin"},
    "alerts.status": {"pending", "accepted", "arrived", "closed"},
    "alerts.level": {"sos", "warn"},
    "alerts.escalation_state": {"timeout_unacked"},
    "notify_tasks.audience": {"family", "community"},
    "notify_tasks.channel": {"inapp", "sms", "wecom"},
    "notify_tasks.status": {"pending", "delivered", "failed", "skipped"},
    "alert_acks.audience": {"family", "community"},
    "alert_acks.role": {"family", "community", "admin"},
}


def sqlite_expect_fail(sql, args=()):
    c = sqlite3.connect(U.os.environ["ANYU_DB_PATH"])
    try:
        try:
            c.execute(sql, args)
            c.commit()
            return False
        except sqlite3.IntegrityError:
            c.rollback()
            return True
    finally:
        c.close()


class SchemaContract(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        db.init()
        cls.eid = db.ex("INSERT INTO elders(name,display,device_status,created_at) VALUES(?,?,?,?)",
                        ("契约测试老人", "契约老人", "online", db.now()))
        cls.aid = service.create_sos(cls.eid, "紧急求助：契约测试", source="test")["alert_id"]
        U.notify_tasks.process_due(alert_id=cls.aid)
        cls.fam_user = {"id": 9001, "name": "契约家属", "role": "family"}
        cls.comm_user = {"id": 9002, "name": "契约社区", "role": "community"}

    # ------------------------------------------------------------------ 1
    def test_01_tables_and_columns_exist(self):
        tables = {r["name"] for r in db.q(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        for t in ("notify_tasks", "alert_acks", "audit_logs", "alerts", "users"):
            self.assertIn(t, tables)
        cols = lambda t: {r["name"] for r in db.q("PRAGMA table_info(%s)" % t)}
        for c in ("ack_at", "ack_by", "ack_by_name", "ack_by_role",
                  "escalation_state", "escalated_at", "close_result"):
            self.assertIn(c, cols("alerts"), c)
        self.assertTrue({"audience", "channel", "status", "attempts", "max_attempts",
                         "dedupe_key", "last_error", "next_attempt_at", "delivered_at"}
                        <= cols("notify_tasks"))
        self.assertTrue({"alert_id", "user_id", "user_name", "role", "audience", "acked_at", "note"}
                        <= cols("alert_acks"))
        self.assertTrue({"at", "actor_id", "actor_name", "actor_role", "action",
                         "target_type", "target_id", "elder_id", "result", "detail"}
                        <= cols("audit_logs"))
        v = db.q1("SELECT value FROM settings WHERE key='schema_version'")
        self.assertEqual(v["value"], db.SCHEMA_VERSION)

    # ------------------------------------------------------------------ 2
    def test_02_check_constraints_reject_invalid_enums(self):
        # users.role
        self.assertTrue(sqlite_expect_fail(
            "INSERT INTO users(role,name,phone,pwd_hash,pwd_salt,created_at) VALUES(?,?,?,?,?,?)",
            ("hacker", "x", "13900000999", "h", "s", db.now())))
        # notify_tasks.audience / channel / status
        for bad in ("audience", "channel", "status"):
            args = {"audience": ("stranger", "inapp", "pending"),
                    "channel": ("family", "pigeon", "pending"),
                    "status": ("family", "inapp", "unknown")}[bad]
            self.assertTrue(sqlite_expect_fail(
                "INSERT INTO notify_tasks(alert_id,elder_id,audience,channel,status,dedupe_key,"
                "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (self.aid, self.eid, args[0], args[1], args[2],
                 "bad-%s-%s" % (bad, args[1]), "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")), bad)
        # alert_acks.audience + UNIQUE(alert_id,audience)
        self.assertTrue(sqlite_expect_fail(
            "INSERT INTO alert_acks(alert_id,user_id,role,audience,acked_at) VALUES(?,?,?,?,?)",
            (self.aid, 1, "family", "stranger", "2026-01-01T00:00:00Z")))
        r1 = service.ack_alert(self.aid, self.fam_user)
        self.assertTrue(r1["ok"])
        self.assertTrue(sqlite_expect_fail(
            "INSERT INTO alert_acks(alert_id,user_id,role,audience,acked_at) VALUES(?,?,?,?,?)",
            (self.aid, 2, "family", "family", "2026-01-01T00:00:00Z")))

    # ------------------------------------------------------------------ 3
    def test_03_actual_enum_values_are_within_contract(self):
        r2 = service.ack_alert(self.aid, self.comm_user)
        self.assertTrue(r2["ok"])
        service.close_alert(self.aid, self.fam_user, "契约测试结案：已说明")
        pairs = {
            "users.role": ("users", "role"),
            "alerts.status": ("alerts", "status"),
            "alerts.level": ("alerts", "level"),
            "alerts.escalation_state": ("alerts", "escalation_state"),
            "notify_tasks.audience": ("notify_tasks", "audience"),
            "notify_tasks.channel": ("notify_tasks", "channel"),
            "notify_tasks.status": ("notify_tasks", "status"),
            "alert_acks.audience": ("alert_acks", "audience"),
            "alert_acks.role": ("alert_acks", "role"),
        }
        for key, (t, col) in pairs.items():
            vals = {r["v"] for r in db.q("SELECT DISTINCT %s AS v FROM %s" % (col, t))
                    if r["v"] is not None}
            self.assertTrue(vals <= ENUMS[key], "%s 出现契约外取值: %s" % (key, vals - ENUMS[key]))

    # ------------------------------------------------------------------ 4
    def test_04_time_format_contract(self):
        t = db.q1("SELECT * FROM notify_tasks WHERE alert_id=? LIMIT 1", (self.aid,))
        self.assertRegex(t["created_at"], ISO_RE)
        self.assertRegex(t["updated_at"], ISO_RE)
        a = db.q1("SELECT * FROM alerts WHERE id=?", (self.aid,))
        self.assertRegex(a["raised_at"], LEGACY_RE)       # 旧列：契约例外，保留东八区墙钟
        self.assertRegex(a["ack_at"], ISO_RE)             # 新列：UTC ISO8601
        ack = db.q1("SELECT * FROM alert_acks WHERE alert_id=? LIMIT 1", (self.aid,))
        self.assertRegex(ack["acked_at"], ISO_RE)
        au = db.q1("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 1")
        self.assertRegex(au["at"], ISO_RE)
        self.assertEqual(timefmt.local_display("2026-12-22T14:00:00Z"), "2026-12-22 22:00:00")
        self.assertTrue(timefmt.is_iso_utc("2026-12-22T14:00:00Z"))
        self.assertFalse(timefmt.is_iso_utc("2026-12-22 22:00:00"))

    # ------------------------------------------------------------------ 5
    def test_05_migration_is_idempotent_on_legacy_schema(self):
        tmp = tempfile.mkdtemp(prefix="anyu-mig-")
        p = os.path.join(tmp, "old.db")
        try:
            c = sqlite3.connect(p)
            c.executescript("""
                CREATE TABLE elders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, display TEXT, created_at TEXT NOT NULL);
                CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, name TEXT NOT NULL, phone TEXT NOT NULL UNIQUE, pwd_hash TEXT NOT NULL, pwd_salt TEXT NOT NULL, elder_id INTEGER, relation TEXT, created_at TEXT NOT NULL);
                CREATE TABLE alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, elder_id INTEGER NOT NULL, level TEXT NOT NULL, title TEXT NOT NULL, detail TEXT, source TEXT, status TEXT NOT NULL DEFAULT 'pending', raised_at TEXT NOT NULL);
                INSERT INTO elders(name,display,created_at) VALUES('旧数据','旧老人','2026-01-01 00:00:00');
                INSERT INTO alerts(elder_id,level,title,status,raised_at) VALUES(1,'warn','旧告警','pending','2026-01-01 00:00:00');
            """)
            c.commit()
            c.close()

            s1 = mig.migrate(p)
            self.assertIn("notify_tasks", s1["tables_created"])
            self.assertIn("alert_acks", s1["tables_created"])
            self.assertIn("audit_logs", s1["tables_created"])
            for col in ("alerts.ack_at", "alerts.escalation_state", "alerts.close_result",
                        "users.verified", "elders.watch"):
                self.assertIn(col, s1["columns_added"])
            # 旧数据保留
            c = sqlite3.connect(p)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM elders").fetchone()[0], 1)
            c.execute("INSERT INTO audit_logs(at,action,result) VALUES('2026-01-01T00:00:00Z','sos.create','ok')")
            c.commit()
            c.close()

            s2 = mig.migrate(p)
            self.assertEqual(s2["tables_created"], [])
            self.assertEqual(s2["columns_added"], [])
            c = sqlite3.connect(p)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0],
                             db.SCHEMA_VERSION)
            c.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------------------------------ 6
    def test_06_backup_and_rollback(self):
        tmp = tempfile.mkdtemp(prefix="anyu-roll-")
        p = os.path.join(tmp, "b.db")
        try:
            mig.migrate(p)
            c = sqlite3.connect(p)
            c.execute("INSERT INTO audit_logs(at,action,result) VALUES('2026-01-01T00:00:00Z','before','ok')")
            c.commit()
            c.close()

            bak = mig.backup(p)
            self.assertTrue(os.path.isfile(bak))
            self.assertEqual(mig._sha(bak), mig._sha(p))

            c = sqlite3.connect(p)
            c.execute("INSERT INTO audit_logs(at,action,result) VALUES('2026-01-02T00:00:00Z','after','ok')")
            c.commit()
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_logs WHERE action='after'").fetchone()[0], 1)
            c.close()

            r = mig.rollback(p, bak)   # 连接必须已关闭，Windows 下才能替换含 -wal 的库文件
            self.assertTrue(os.path.isfile(r["safety_copy"]))
            self.assertEqual(mig._sha(bak), mig._sha(p))
            c = sqlite3.connect(p)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_logs WHERE action='after'").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_logs WHERE action='before'").fetchone()[0], 1)
            c.close()
            # 回滚前当前库另存，仍可找回被丢弃的写入
            c = sqlite3.connect(r["safety_copy"])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_logs WHERE action='after'").fetchone()[0], 1)
            c.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
