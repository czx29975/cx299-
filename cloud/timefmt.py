# -*- coding: utf-8 -*-
"""时间格式契约的唯一实现（M6 起全部新表/新字段统一走这里）。

约定：
  * 存储与传输：UTC，ISO8601，秒级，带 Z 后缀，例如 2026-12-22T14:05:00Z；
  * 展示：由前端/调用方转换到本地时区（东八区）。
旧表（alerts/meds/messages 等）历史上用的是"东八区本地墙钟字符串"，
本轮不做一次性大迁移，差异与计划记录在 docs/SCHEMA_CONTRACT.md。
"""
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
BEIJING = timezone(timedelta(hours=8))


def utc_now():
    return datetime.now(UTC)


def iso(dt=None):
    """datetime -> 'YYYY-MM-DDTHH:MM:SSZ'（UTC）。"""
    if dt is None:
        dt = utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now_iso():
    return iso()


def parse_iso(s):
    """解析 'YYYY-MM-DDTHH:MM:SSZ' 或带偏移的 ISO8601，返回带时区的 datetime；失败返回 None。"""
    try:
        t = str(s or "").strip()
        if t.endswith("Z"):
            t = t[:-1] + "+00:00"
        dt = datetime.fromisoformat(t)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def local_display(s):
    """ISO8601 UTC -> 东八区展示字符串，如 '2026-12-22 22:05'；解析失败原样返回。"""
    dt = parse_iso(s)
    if not dt:
        return s
    return dt.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def is_iso_utc(s):
    return isinstance(s, str) and len(s) == 20 and s.endswith("Z") and parse_iso(s) is not None
