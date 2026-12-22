# -*- coding: utf-8 -*-
"""持久化通知任务（M2）。

设计要点（取舍见 docs/engineering-decision.md）：
  * 任务行与 SOS 工单在同一个 SQLite 事务里写入，要么都成功，要么都不存在；
  * 每条任务只代表「一个受众 × 一个通道」的一次投递，状态含义严格：
      pending   排队中（还没尝试，或失败后等待重试）
      delivered 该通道已确认送达（inapp 表示系统内可见，**不代表有人看过**）
      failed    尝试过、重试耗尽仍失败，last_error 写原因
      skipped   通道未配置/无可用联系人，**没有发送**，不计重试
  * 去重：dedupe_key = alert:{id}:{audience}:{channel}，唯一索引兜底；
  * 重试：最多 max_attempts 次，间隔递增，失败原因保留在 last_error；
  * 重启恢复：任务在库里，服务重启后由 jobs 循环继续处理 pending 行。
"""
import threading
import time
from datetime import timedelta

import audit
import db
import timefmt

AUDIENCES = ("family", "community")
CHANNELS = ("inapp", "sms", "wecom")
STATUSES = ("pending", "delivered", "failed", "skipped")

MAX_ATTEMPTS = 2
RETRY_DELAY_SEC = 30


def _now():
    return timefmt.utc_now_iso()


def capability():
    """各通道当前是否具备真实发送能力（未配置就绝不当成可用）。"""
    import notify
    import sms
    wecom = bool((db.setting_get("notify_wecom") or "").strip())
    try:
        sms_ready = bool(sms.provider_ready())
    except Exception:
        sms_ready = False
    try:
        voice_ready = bool(notify.voice_ready())
    except Exception:
        voice_ready = False
    return {"inapp": True, "sms": sms_ready, "voice": voice_ready, "wecom": wecom}


def default_specs():
    """一条 SOS 默认要建的通知任务：家属与社区各自独立、通道分开。"""
    return [
        ("family", "inapp"),
        ("family", "sms"),
        ("community", "inapp"),
        ("community", "wecom"),
    ]


def insert_tasks(conn, alert_id, elder_id, specs=None, now=None):
    """在调用方给定的事务连接里插入任务行；返回插入条数。"""
    now = now or _now()
    n = 0
    for audience, channel in (specs or default_specs()):
        key = "alert:%s:%s:%s" % (alert_id, audience, channel)
        cur = conn.execute(
            "INSERT INTO notify_tasks"
            "(alert_id,elder_id,audience,channel,status,attempts,max_attempts,dedupe_key,"
            " created_at,updated_at) VALUES(?,?,?,?,'pending',0,?,?,?,?)",
            (alert_id, elder_id, audience, channel,
             MAX_ATTEMPTS if channel != "inapp" else 1, key, now, now))
        n += cur.rowcount
    return n


def rows(alert_id):
    return db.q("SELECT * FROM notify_tasks WHERE alert_id=? ORDER BY id", (alert_id,))


def summary(alert_id):
    """给接口/界面用的真实投递摘要。只描述任务行的状态，绝不外推成"人已收到"。"""
    items = rows(alert_id)
    counts = {"pending": 0, "delivered": 0, "failed": 0, "skipped": 0}
    for t in items:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    return {
        "counts": counts,
        "total": len(items),
        "channels": capability(),
        "items": [{"audience": t["audience"], "channel": t["channel"], "status": t["status"],
                   "attempts": t["attempts"], "last_error": t["last_error"],
                   "updated_at": t["updated_at"]} for t in items],
        "note": "counts 只表示通知任务的投递状态；delivered 不等于已有人查看，也不代表已有人接单",
    }


def _audit(t, st, attempts, error=None):
    action = {"delivered": "notify.delivered", "skipped": "notify.skipped",
              "failed": "notify.failed", "pending": "notify.retry"}.get(st, "notify." + st)
    result = {"delivered": "ok", "skipped": "not_sent", "failed": "failed",
              "pending": "retry"}.get(st, st)
    detail = "audience=%s channel=%s attempts=%s" % (t["audience"], t["channel"], attempts)
    if error and st in ("failed", "skipped"):
        detail += " reason=%s" % error
    try:
        audit.log(action, actor=None, target_type="alert", target_id=t["alert_id"],
                  elder_id=t["elder_id"], result=result, detail=detail)
    except Exception as ex:      # 审计失败不影响任务状态
        print("[tasks] 审计写入失败：%s" % ex, flush=True)


def _mark(t, status, detail=None, error=None, now=None):
    now = now or _now()
    if status == "delivered":
        db.ex("UPDATE notify_tasks SET status='delivered', attempts=attempts+1, delivered_at=?,"
              " updated_at=?, next_attempt_at=NULL, last_error=NULL, detail=COALESCE(?,detail)"
              " WHERE id=?", (now, now, detail, t["id"]))
        _audit(t, "delivered", int(t["attempts"] or 0) + 1)
        return "delivered"
    if status == "skipped":
        db.ex("UPDATE notify_tasks SET status='skipped', updated_at=?, next_attempt_at=NULL,"
              " last_error=?, detail=COALESCE(?,detail) WHERE id=?",
              (now, (error or "通道不可用，未发送")[:200], detail, t["id"]))
        _audit(t, "skipped", int(t["attempts"] or 0), error)
        return "skipped"
    # failed：未到上限就留在 pending 等下次重试
    attempts = int(t["attempts"] or 0) + 1
    maxa = int(t["max_attempts"] or MAX_ATTEMPTS)
    err = (error or "发送失败")[:200]
    if attempts >= maxa:
        db.ex("UPDATE notify_tasks SET status='failed', attempts=?, updated_at=?,"
              " next_attempt_at=NULL, last_error=?, detail=COALESCE(?,detail) WHERE id=?",
              (attempts, now, err, detail, t["id"]))
        _audit(t, "failed", attempts, err)
        return "failed"
    nxt = timefmt.iso(timefmt.utc_now() + timedelta(seconds=RETRY_DELAY_SEC * attempts))
    db.ex("UPDATE notify_tasks SET status='pending', attempts=?, updated_at=?,"
          " next_attempt_at=?, last_error=?, detail=COALESCE(?,detail) WHERE id=?",
          (attempts, now, nxt, err, detail, t["id"]))
    _audit(t, "pending", attempts, err)
    return "pending"


def _deliver_inapp(t, now):
    # 系统内可见：工单/通知列表本来就查同一份库。inapp 能"送达"的仅此而已。
    return _mark(t, "delivered", detail="系统内告警列表可见（不代表已查看，也不代表已有人接单）", now=now)


def _deliver_sms(t, now):
    import sms
    if not sms.provider_ready():
        return _mark(t, "skipped", detail="短信通道未发送",
                     error="短信网关未配置，未发送", now=now)
    contacts = db.q("SELECT name,phone FROM elder_contacts WHERE elder_id=? AND can_call=1"
                    " ORDER BY priority, id", (t["elder_id"],))
    if not contacts:
        return _mark(t, "skipped", detail="无可用紧急联系人", error="没有可发送的紧急联系人，未发送", now=now)
    alert = db.q1("SELECT * FROM alerts WHERE id=?", (t["alert_id"],)) or {}
    e = db.q1("SELECT display,name FROM elders WHERE id=?", (t["elder_id"],)) or {}
    who = e.get("display") or e.get("name") or "老人"
    reason = (alert.get("title") or "紧急求助").replace("紧急求助：", "")[:30]
    ok_n, errs = 0, []
    for c in contacts:
        try:
            r = sms.send_alert(c["phone"], who, reason, alert_id=t["alert_id"])
            if r.get("ok"):
                ok_n += 1
            else:
                errs.append(str(r.get("error") or "发送失败"))
        except Exception as ex:
            errs.append(str(ex))
    if ok_n == len(contacts):
        return _mark(t, "delivered", detail="短信网关返回成功（%d 位联系人）" % ok_n, now=now)
    return _mark(t, "failed", error="; ".join(errs)[:200] or "短信发送失败", now=now)


def _deliver_wecom(t, now):
    import notify
    url = (db.setting_get("notify_wecom") or "").strip()
    if not url:
        return _mark(t, "skipped", detail="企业微信通道未发送",
                     error="企业微信 webhook 未配置，未发送", now=now)
    alert = db.q1("SELECT * FROM alerts WHERE id=?", (t["alert_id"],)) or {}
    e = db.q1("SELECT * FROM elders WHERE id=?", (t["elder_id"],)) or {}
    text = notify.build_text(alert, e)
    try:
        status, raw = notify._post(url, {"msgtype": "text", "text": {"content": text}})
        if 200 <= status < 300:
            return _mark(t, "delivered", detail="企业微信 webhook 返回 HTTP %s" % status, now=now)
        return _mark(t, "failed", error="企业微信返回 HTTP %s: %s" % (status, raw[:80]), now=now)
    except Exception as ex:
        return _mark(t, "failed", error="企业微信请求失败：%s" % str(ex)[:120], now=now)


def _run_one(t, now=None):
    now = now or _now()
    try:
        if t["channel"] == "inapp":
            return _deliver_inapp(t, now)
        if t["channel"] == "sms":
            return _deliver_sms(t, now)
        if t["channel"] == "wecom":
            return _deliver_wecom(t, now)
        return _mark(t, "skipped", error="未知通道，未发送", now=now)
    except Exception as ex:
        return _mark(t, "failed", error="处理异常：%s" % str(ex)[:150], now=now)


def process_due(alert_id=None, limit=100, now=None):
    """处理到期的 pending 任务；返回本次计数。可被 jobs 循环、接口与测试直接调用。"""
    now = now or _now()
    sql = ("SELECT * FROM notify_tasks WHERE status='pending'"
           " AND (next_attempt_at IS NULL OR next_attempt_at<=?)")
    args = [now]
    if alert_id:
        sql += " AND alert_id=?"
        args.append(alert_id)
    sql += " ORDER BY id LIMIT ?"
    args.append(limit)
    tasks = db.q(sql, tuple(args))
    out = {"processed": len(tasks), "delivered": 0, "failed": 0, "skipped": 0, "pending": 0}
    for t in tasks:
        st = _run_one(t, now)
        out[st] = out.get(st, 0) + 1
    return out


def kick(alert_id=None):
    """创建工单后尽快处理一次，不让请求线程等外部网络。"""
    def run():
        time.sleep(0.05)
        try:
            process_due(alert_id=alert_id)
        except Exception as ex:
            print("[tasks] 异步处理失败：%s" % ex, flush=True)

    threading.Thread(target=run, name="anyu-tasks", daemon=True).start()
