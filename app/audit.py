# -*- coding: utf-8 -*-
"""操作审计（M5）：只记"谁、何时、做了什么、结果"，不记敏感内容。

明确不写入：密码、验证码、分享码/token、手机号全号、症状/病情原文、结案结果原文。
detail 只允许放结构化元信息（channel=..., audience=..., attempts=..., state=...）。
"""
import re

import db
import timefmt

ACTIONS = (
    "sos.create", "sos.duplicate",
    "notify.delivered", "notify.failed", "notify.skipped", "notify.retry",
    "ack.create", "ack.duplicate",
    "alert.accept", "alert.arrive", "alert.close", "alert.reopen",
    "escalation.timeout",
    "guard_mode.change",
    "checkin.create",
    "checkin.schedule.change",
)

_PHONE_RE = re.compile(r"1\d{10}")
_SECRET_RE = re.compile(r"(密码|验证码|sharecode|分享码|token|password|pwd)[=:：\s]*\S*", re.I)


def scrub(text, limit=200):
    """把手机号/疑似凭据从 detail 里抹掉；调用方本来就不该传这些。"""
    t = str(text or "")
    t = _PHONE_RE.sub("1**********", t)
    t = _SECRET_RE.sub("[已过滤]", t)
    return t[:limit]


def log(action, actor=None, target_type=None, target_id=None, elder_id=None,
        result="ok", detail="", conn=None):
    """写一条审计。传入 conn 时随调用方事务一起提交（保证与业务同生共死）。"""
    actor = actor or {}
    row = (
        timefmt.utc_now_iso(),
        actor.get("id"),
        (actor.get("name") or "系统")[:40],
        actor.get("role") or "system",
        action,
        target_type,
        target_id,
        elder_id,
        (result or "ok")[:20],
        scrub(detail) if detail else None,
    )
    sql = ("INSERT INTO audit_logs(at,actor_id,actor_name,actor_role,action,"
           "target_type,target_id,elder_id,result,detail) VALUES(?,?,?,?,?,?,?,?,?,?)")
    if conn is not None:
        conn.execute(sql, row)
        return None
    return db.ex(sql, row)


def recent(limit=100, action=None, elder_id=None):
    sql = "SELECT * FROM audit_logs"
    where, args = [], []
    if action:
        where.append("action=?")
        args.append(action)
    if elder_id:
        where.append("elder_id=?")
        args.append(int(elder_id))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(max(1, min(500, int(limit or 100))))
    rows = db.q(sql, tuple(args))
    for r in rows:
        r["at_local"] = timefmt.local_display(r["at"])
    return rows
