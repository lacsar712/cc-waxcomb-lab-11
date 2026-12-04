# -*- coding: utf-8 -*-
"""蜂群册只读投影：折射簿与联读闸共用同一份「已建档集合」，避免两处各自判草稿。"""
from __future__ import annotations

from typing import Any

from db import connect


def _latest_rows() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM hive_registry ORDER BY id DESC"
        ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = dict(r)
        latest.setdefault(str(d["hive_no"]), d)
    return list(latest.values())


def registered_hive_nos() -> set[str]:
    """已建档 = 正式 / 休蜂；草稿剔出。建档键 registered_at 捺进即认，不随状态回刷丢失。"""
    return {str(r["hive_no"]) for r in _latest_rows() if r.get("registered_at")}


def latest_status(hive_no: str | None) -> str | None:
    if not hive_no:
        return None
    with connect() as conn:
        r = conn.execute(
            "SELECT status FROM hive_registry WHERE hive_no=? ORDER BY id DESC LIMIT 1", (hive_no,)
        ).fetchone()
    return str(r["status"]) if r else None
