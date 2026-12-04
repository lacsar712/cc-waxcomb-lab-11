# -*- coding: utf-8 -*-
"""蜂巢脾蜜检台 · 蜂群册（养蜂主链，非渥堆/色牢度/冷链同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import hive_registry_read
from services.policy import (
    DRAFT_HIVE_NO_REFRACT,
    REGISTERED_NO_ROLLBACK,
    BLOCK_REASONS,
    can_open_harvest,
    can_refract,
    PolicyError,
)


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    """蜂群详情：建档徽章只看建档键，开班灯与折射灯各自独立。"""
    item = dict(row)
    registered = bool(item.get("registered_at"))
    item["registered"] = registered
    item["registration_badge"] = "已建档" if registered else "未建档"
    item["can_open_harvest"] = can_open_harvest(str(item.get("status") or None))[0]
    item["can_open_harvest_reason"] = can_open_harvest(str(item.get("status") or None))[1]
    ref_ok, ref_msg = can_refract(str(item.get("status") or None))
    item["can_refract"] = ref_ok and registered
    item["refract_block_code"] = None if item["can_refract"] else DRAFT_HIVE_NO_REFRACT
    item["refract_block_reason"] = None if item["can_refract"] else ref_msg
    return item


decorate = _decorate


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM hive_registry ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_decorate(dict(r)) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM hive_registry WHERE id=?", (item_id,)).fetchone()
    return _decorate(dict(r)) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("hive_no") in (None, ""):
        raise ValueError("hive_no不能为空")
    if data.get("yard") in (None, ""):
        raise ValueError("yard不能为空")
    if data.get("frames") in (None, ""):
        raise ValueError("frames不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["frames"] = float(data["frames"])

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    # 建档键：创建即正式/休蜂则当场捺进；草稿留空，等切正式时补捺。
    data["registered_at"] = data["created_at"] if data["status"] in ("正式", "休蜂") else None
    if 'actor' in ['hive_no', 'yard', 'frames', 'status', 'note', 'actor', 'created_at', 'updated_at', 'registered_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['hive_no', 'yard', 'frames', 'status', 'note', 'actor', 'created_at', 'updated_at', 'registered_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO hive_registry (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("hive_registry", item_id, "create", "蜂群册写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("hive_registry", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    if old.get("registered_at") and status == "草稿":
        # 建档键捺进后切流账册只进不退，拒回刷草稿。
        raise PolicyError(REGISTERED_NO_ROLLBACK)
    registered_at = old.get("registered_at")
    if not registered_at and status in ("正式", "休蜂"):
        registered_at = now_iso()
    with connect() as conn:
        conn.execute(
            "UPDATE hive_registry SET status=?, registered_at=?, updated_at=? WHERE id=?",
            (status, registered_at, now_iso(), item_id),
        )
        conn.commit()
    audit("hive_registry", item_id, "status", transition_note("hive_registry", str(old.get("status")), status), actor)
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
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    registered = sum(1 for r in rows if r.get("registered"))
    return {"title": "蜂群册", "total": len(rows), "by_status": by, "registered_total": registered, "draft_total": len(rows) - registered}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "hive_svc.py",
        "title": "蜂群册",
        "table": "hive_registry",
        "summary": summarize(),
        "note": "蜂群册写口只服务本工序；下游可读须走 hive_gate 联读。",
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
        "hive": _decorate(dict(hive)) if hive else None,
        "shift": dict(shift) if shift else None,
        "comb": dict(comb) if comb else None,
        "extract": dict(extract) if extract else None,
        "moisture": dict(moisture) if moisture else None,
        "adulteration": dict(adul) if adul else None,
        "fill": dict(fill) if fill else None,
        "label": dict(label) if label else None,
    }


def wax_check_01() -> str:
    """蜂场值班核对 1：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_02() -> str:
    """蜂场值班核对 2：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_03() -> str:
    """蜂场值班核对 3：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_04() -> str:
    """蜂场值班核对 4：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_05() -> str:
    """蜂场值班核对 5：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_06() -> str:
    """蜂场值班核对 6：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_07() -> str:
    """蜂场值班核对 7：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_08() -> str:
    """蜂场值班核对 8：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_09() -> str:
    """蜂场值班核对 9：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_10() -> str:
    """蜂场值班核对 10：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_11() -> str:
    """蜂场值班核对 11：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_12() -> str:
    """蜂场值班核对 12：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_13() -> str:
    """蜂场值班核对 13：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_14() -> str:
    """蜂场值班核对 14：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_15() -> str:
    """蜂场值班核对 15：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_check_16() -> str:
    """蜂场值班核对 16：蜂群册与邻工序对照。"""
    s = summarize()
    return '蜂群册核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def wax_bundle() -> list[str]:
    return [fn() for fn in [wax_check_01, wax_check_02, wax_check_03, wax_check_04, wax_check_05, wax_check_06, wax_check_07, wax_check_08, wax_check_09, wax_check_10, wax_check_11, wax_check_12, wax_check_13, wax_check_14, wax_check_15, wax_check_16]]
