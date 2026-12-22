# -*- coding: utf-8 -*-
"""数据库迁移/备份/回滚小工具（M6）。纯标准库，不依赖服务是否在运行。

    python scripts/migrate_db.py status   [--db app/data/anyu.db]
    python scripts/migrate_db.py backup   [--db app/data/anyu.db]
    python scripts/migrate_db.py migrate  [--db app/data/anyu.db]   # 先备份再迁移（幂等）
    python scripts/migrate_db.py rollback --backup <备份文件> [--db app/data/anyu.db]

说明：
  * 迁移只做「建缺失的表/索引 + 补缺失的列」（CREATE IF NOT EXISTS / ADD COLUMN），
    不删除、不改写任何旧数据；重复执行第二次不会再加任何东西（幂等）。
  * 每次 migrate 之前强制先做一份带时间戳的备份，放在数据库同目录 backups/ 下。
  * rollback 会先给当前库再做一份 pre-rollback 备份，然后整库替换为指定备份。
  * 本工具默认指向 app/data/anyu.db；做试验请显式传 --db 指向临时文件。
"""
import argparse
import hashlib
import os
import shutil
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import db as appdb   # noqa: E402  只读 SCHEMA / MIGRATIONS / SCHEMA_VERSION 常量

DEFAULT_DB = os.path.join(ROOT, "app", "data", "anyu.db")


def _connect(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def backup(db_path, tag="backup"):
    os.makedirs(os.path.join(os.path.dirname(os.path.abspath(db_path)), "backups"), exist_ok=True)
    base = os.path.splitext(os.path.basename(db_path))[0]
    dst = os.path.join(os.path.dirname(os.path.abspath(db_path)), "backups",
                       "%s-%s-%s.db" % (base, tag, _stamp()))
    n = 1
    while os.path.exists(dst):
        dst = dst[:-3] + "-%d.db" % n
        n += 1
    shutil.copy2(db_path, dst)
    return dst


def migrate(db_path):
    """幂等迁移。返回统计：新增的表、补的列、schema_version。"""
    stats = {"tables_before": 0, "tables_created": [], "columns_added": [], "schema_version": appdb.SCHEMA_VERSION}
    c = _connect(db_path)
    try:
        before = sorted(r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
        stats["tables_before"] = len(before)
        c.executescript(appdb.SCHEMA)
        after = set(r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
        stats["tables_created"] = sorted(after - set(before))
        for table, col, decl in appdb.MIGRATIONS:
            cols = [r[1] for r in c.execute("PRAGMA table_info(%s)" % table)]
            if not cols:
                continue
            if col not in cols:
                c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, decl))
                stats["columns_added"].append("%s.%s" % (table, col))
        c.execute("INSERT INTO settings(key,value) VALUES('schema_version',?)"
                  " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (appdb.SCHEMA_VERSION,))
        c.commit()
    finally:
        c.close()      # 必须显式关闭，否则 Windows 下 -wal 文件被占用，回滚替换会失败
    return stats


def rollback(db_path, backup_path):
    if not os.path.isfile(backup_path):
        raise SystemExit("备份文件不存在：%s" % backup_path)
    safety = backup(db_path, tag="pre-rollback")
    # 清掉 WAL 残余，避免旧 WAL 与新库文件混用
    for suffix in ("-wal", "-shm"):
        p = db_path + suffix
        if os.path.exists(p):
            os.remove(p)
    shutil.copy2(backup_path, db_path)
    return {"restored_from": backup_path, "safety_copy": safety}


def status(db_path):
    c = _connect(db_path)
    try:
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        ver = None
        if "settings" in tables:
            r = c.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()
            ver = r[0] if r else None
        cols = {}
        for t in ("alerts", "notify_tasks", "alert_acks", "audit_logs"):
            if t in tables:
                cols[t] = [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)]
        counts = {}
        for t in ("users", "elders", "alerts", "notify_tasks", "alert_acks", "audit_logs"):
            if t in tables:
                counts[t] = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        return {"db": db_path, "tables": tables, "schema_version": ver,
                "expected_schema_version": appdb.SCHEMA_VERSION, "columns": cols, "counts": counts}
    finally:
        c.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="安语数据库迁移/备份/回滚")
    ap.add_argument("cmd", choices=["status", "backup", "migrate", "rollback"])
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--backup", default="", help="rollback 时指定要恢复的备份文件")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.db):
        print("数据库不存在：%s" % a.db)
        return 2
    if a.cmd == "status":
        st = status(a.db)
        print("数据库：%s" % st["db"])
        print("表数量：%d  schema_version=%s（期望 %s）" % (len(st["tables"]), st["schema_version"], st["expected_schema_version"]))
        print("关键表行数：%s" % st["counts"])
        for t, cols in st["columns"].items():
            print("  %s: %s" % (t, ", ".join(cols)))
        return 0
    if a.cmd == "backup":
        dst = backup(a.db)
        print("已备份：%s  sha256=%s" % (dst, _sha(dst)[:16]))
        return 0
    if a.cmd == "migrate":
        dst = backup(a.db, tag="pre-migrate")
        print("迁移前备份：%s" % dst)
        st = migrate(a.db)
        print("迁移完成：新建表 %s；补列 %s；schema_version=%s" %
              (st["tables_created"] or "无", st["columns_added"] or "无", st["schema_version"]))
        return 0
    if a.cmd == "rollback":
        if not a.backup:
            print("rollback 必须用 --backup 指定备份文件")
            return 2
        r = rollback(a.db, a.backup)
        print("已回滚：%s（回滚前当前库另存为 %s）" % (r["restored_from"], r["safety_copy"]))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
