# -*- coding: utf-8 -*-
"""蜂巢脾蜜检台 · 水分折射（养蜂主链，非渥堆/色牢度/冷链同骨）。"""
from __future__ import annotations

from typing import Any

import sqlite3

from db import audit, connect, now_iso
from services import hive_registry_read


def _registered_set() -> set[str]:
    """折射簿只认已建档集合：正式 / 休蜂；草稿剔出。"""
    return hive_registry_read.registered_hive_nos()


def _hive_status(hive_no: str | None) -> str | None:
    if not hive_no:
        return None
    return hive_registry_read.latest_status(hive_no)


def _block_for(hive_no: str | None) -> tuple[str | None, str | None]:
    """返回 (拦阻码, 拦阻原因)；拦阻只认已建档集合，与写口共用同一份。"""
    from services.policy import (
        DRAFT_HIVE_NO_REFRACT,
        MISSING_HIVE_NO_REFRACT,
        BLOCK_REASONS,
    )

    if not hive_no:
        return MISSING_HIVE_NO_REFRACT, BLOCK_REASONS[MISSING_HIVE_NO_REFRACT]
    status = _hive_status(hive_no)
    if status is None:
        return MISSING_HIVE_NO_REFRACT, BLOCK_REASONS[MISSING_HIVE_NO_REFRACT]
    if hive_no not in _registered_set():
        if status == "草稿":
            return DRAFT_HIVE_NO_REFRACT, BLOCK_REASONS[DRAFT_HIVE_NO_REFRACT]
        return MISSING_HIVE_NO_REFRACT, BLOCK_REASONS[MISSING_HIVE_NO_REFRACT]
    return None, None


def _shift_hive_no(shift_no: str) -> str | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT hive_no FROM harvest_shift WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)
        ).fetchone()
    return str(row["hive_no"]) if row else None


def hydrate(row: dict[str, Any]) -> dict[str, Any]:
    """刷新折射行的蜂群归属、建档状态与拦阻码；明细页据此封死测次。"""
    item = dict(row)
    hive_no = item.get("hive_no") or _shift_hive_no(str(item.get("shift_no") or ""))
    item["hive_no"] = hive_no
    item["hive_status"] = _hive_status(hive_no)
    item["hive_registered"] = bool(hive_no) and item["hive_status"] in ("正式", "休蜂")
    code, reason = _block_for(hive_no)
    item["block_code"] = code
    item["block_reason"] = reason
    item["detail_allowed"] = code is None
    return item


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM moisture_refract ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [hydrate(dict(r)) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM moisture_refract WHERE id=?", (item_id,)).fetchone()
    return hydrate(dict(r)) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    from services.policy import DRAFT_HIVE_NO_REFRACT, SINGLE_TRACK, PolicyError

    data = dict(payload or {})
    data.setdefault("status", '未测')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("refract_no") in (None, ""):
        raise ValueError("refract_no不能为空")
    if data.get("shift_no") in (None, ""):
        raise ValueError("shift_no不能为空")
    if data.get("brix") in (None, ""):
        raise ValueError("brix不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["brix"] = float(data["brix"])

    shift_no = str(data["shift_no"])
    hive_no = str(data.get("hive_no") or "") or _shift_hive_no(shift_no)
    if not hive_no:
        from services.policy import MISSING_HIVE_NO_REFRACT, BLOCK_REASONS

        raise PolicyError(MISSING_HIVE_NO_REFRACT, BLOCK_REASONS[MISSING_HIVE_NO_REFRACT])
    if hive_no not in _registered_set():
        raise PolicyError(DRAFT_HIVE_NO_REFRACT)

    data["hive_no"] = hive_no
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['refract_no', 'shift_no', 'hive_no', 'brix', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        # 同群单轨：先做存在检查给出拦阻码，再由唯一索引兜住并发抢写。
        exists = conn.execute(
            "SELECT id FROM moisture_refract WHERE hive_no=? LIMIT 1", (hive_no,)
        ).fetchone()
        if exists:
            raise PolicyError(SINGLE_TRACK)
        try:
            cur = conn.execute(
                "INSERT INTO moisture_refract (" + ", ".join(cols) + ") VALUES (" + ph + ")",
                values,
            )
        except sqlite3.IntegrityError as e:
            if "ux_moisture_refract_hive" in str(e) or "moisture_refract.hive_no" in str(e):
                raise PolicyError(SINGLE_TRACK) from e
            raise
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("moisture_refract", item_id, "create", "水分折射写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    from services.policy import PolicyError

    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("moisture_refract", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    if not old.get("detail_allowed"):
        # 草稿/未建档行只读归档：拒因停在水分详情，不落测次。
        raise PolicyError(str(old.get("block_code")), old.get("block_reason"))
    with connect() as conn:
        conn.execute(
            "UPDATE moisture_refract SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("moisture_refract", item_id, "status", transition_note("moisture_refract", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    blocked = 0
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
        if not r.get("detail_allowed"):
            blocked += 1
    return {
        "title": "水分折射",
        "total": len(rows),
        "by_status": by,
        "blocked_total": blocked,
        "official_total": sum(1 for r in rows if r.get("hive_registered")),
    }


def page_bundle() -> dict[str, Any]:
    return {
        "service": "moisture_svc.py",
        "title": "水分折射",
        "table": "moisture_refract",
        "summary": summarize(),
        "note": "水分折射写口只服务本工序；下游可读须走 hive_gate 联读。",
    }


def harvest_snapshot(shift_no: str) -> dict[str, Any]:
    with connect() as conn:
        shift = conn.execute("SELECT * FROM harvest_shift WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        hive = None
        if shift:
            hive = conn.execute("SELECT * FROM hive_registry WHERE hive_no=? ORDER BY id DESC LIMIT 1", (shift["hive_no"],)).fetchone()
        comb = conn.execute("SELECT * FROM comb_sample WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        extract = conn.execute("SELECT * FROM extract_batch WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        moisture = conn.execute("SELECT * FROM moisture_refract WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        adul = conn.execute("SELECT * FROM adulteration_screen WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        fill = conn.execute("SELECT * FROM fill_batch WHERE shift_no=? ORDER BY id DESC LIMIT 1", (shift_no,)).fetchone()
        label = None
        if fill:
            label = conn.execute("SELECT * FROM label_seal WHERE fill_no=? ORDER BY id DESC LIMIT 1", (fill["fill_no"],)).fetchone()
    return {
        "shift_no": shift_no,
        "hive": dict(hive) if hive else None,
        "shift": dict(shift) if shift else None,
        "comb": dict(comb) if comb else None,
        "extract": dict(extract) if extract else None,
        "moisture": hydrate(dict(moisture)) if moisture else None,
        "adulteration": dict(adul) if adul else None,
        "fill": dict(fill) if fill else None,
        "label": dict(label) if label else None,
    }


def wax_check_01() -> str:
    """蜂场值班核对 1：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_02() -> str:
    """蜂场值班核对 2：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_03() -> str:
    """蜂场值班核对 3：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_04() -> str:
    """蜂场值班核对 4：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_05() -> str:
    """蜂场值班核对 5：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_06() -> str:
    """蜂场值班核对 6：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_07() -> str:
    """蜂场值班核对 7：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_08() -> str:
    """蜂场值班核对 8：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_09() -> str:
    """蜂场值班核对 9：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_10() -> str:
    """蜂场值班核对 10：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_11() -> str:
    """蜂场值班核对 11：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_12() -> str:
    """蜂场值班核对 12：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_13() -> str:
    """蜂场值班核对 13：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_14() -> str:
    """蜂场值班核对 14：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_15() -> str:
    """蜂场值班核对 15：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def wax_check_16() -> str:
    """蜂场值班核对 16：水分折射与邻工序对照。"""
    s = summarize()
    return '水分折射核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_bundle() -> list[str]:
    return [fn() for fn in [wax_check_01, wax_check_02, wax_check_03, wax_check_04, wax_check_05, wax_check_06, wax_check_07, wax_check_08, wax_check_09, wax_check_10, wax_check_11, wax_check_12, wax_check_13, wax_check_14, wax_check_15, wax_check_16]]
