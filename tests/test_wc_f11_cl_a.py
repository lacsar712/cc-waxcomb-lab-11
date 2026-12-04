# -*- coding: utf-8 -*-
"""折射席五检 · A 席：水分写口对草稿蜂群必须落拦阻码，正式行零增。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("WAXCOMB_DATA", str(ROOT / ".testdata_f11"))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import harvest_svc, hive_svc, moisture_svc  # noqa: E402
from services.policy import DRAFT_HIVE_NO_REFRACT, SINGLE_TRACK  # noqa: E402

HIVE = "HV-易武-05"
SHIFT = "SH-易武-05"
SHIFT_B = "SH-易武-05-B"
SHIFT_F = "SH-易武-05-F"
HIVE_F = "HV-易武-05-F"


def reset_bench() -> None:
    seed_data()
    ensure_db()
    with connect() as conn:
        for table in (
            "moisture_refract",
            "adulteration_screen",
            "comb_sample",
            "extract_batch",
            "fill_batch",
            "harvest_shift",
        ):
            conn.execute("DELETE FROM " + table + " WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM hive_registry WHERE hive_no LIKE 'HV-易武-05%'")
        conn.commit()


def draft_bench() -> None:
    hive_svc.create_item(
        {"hive_no": HIVE, "yard": "易武台", "frames": 20, "status": "草稿", "note": "滴定草稿"},
        "dispatcher",
    )
    harvest_svc.create_item(
        {"shift_no": SHIFT, "hive_no": HIVE, "target_baum": 42.0, "status": "待开"},
        "dispatcher",
    )


def formal_bench() -> None:
    hive_svc.create_item(
        {"hive_no": HIVE_F, "yard": "易武台", "frames": 20, "status": "正式", "note": "已建档"},
        "dispatcher",
    )
    for sno in (SHIFT_F, SHIFT_B):
        harvest_svc.create_item(
            {"shift_no": sno, "hive_no": HIVE_F, "target_baum": 42.0, "status": "待开"},
            "dispatcher",
        )


def raw_legacy_row(shift_no: str, brix: float = 18.2) -> None:
    """模拟修复前已落进账册的折射行（hive_no 仍为空，靠班次回查蜂群）。"""
    with connect() as conn:
        conn.execute(
            "INSERT INTO moisture_refract(refract_no, shift_no, brix, status, note, actor, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            ("MR-易武-05-LEGACY", shift_no, brix, "已测", "修复前落测", "legacy", "2026-12-04T00:00:00+08:00", "2026-12-04T00:00:00+08:00"),
        )
        conn.commit()


def test_a_draft_hive_moisture_write_blocked_and_official_flat():
    reset_bench()
    draft_bench()
    before = moisture_svc.summarize()["official_total"]
    with __import__("pytest").raises(ValueError) as exc:
        moisture_svc.create_item({"refract_no": "MR-易武-05", "shift_no": SHIFT, "brix": 18.2}, "dispatcher")
    assert getattr(exc.value, "code", "") == DRAFT_HIVE_NO_REFRACT
    assert "草稿蜂群禁开水分折射" in str(exc.value)
    after = moisture_svc.summarize()["official_total"]
    assert after == before
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM moisture_refract WHERE shift_no=?", (SHIFT,)).fetchone()["c"] == 0
        assert conn.execute("SELECT status FROM hive_registry WHERE hive_no=? ORDER BY id DESC LIMIT 1", (HIVE,)).fetchone()["status"] == "草稿"


def test_a_legacy_draft_row_reads_block_code_on_list_and_detail():
    reset_bench()
    draft_bench()
    raw_legacy_row(SHIFT)
    item_id = None
    with connect() as conn:
        item_id = conn.execute("SELECT id FROM moisture_refract WHERE shift_no=?", (SHIFT,)).fetchone()["id"]
    items = [r for r in moisture_svc.list_items(1000) if r["shift_no"] == SHIFT]
    assert len(items) == 1
    assert items[0]["block_code"] == DRAFT_HIVE_NO_REFRACT
    assert items[0]["block_reason"] == "草稿蜂群禁开水分折射"
    assert items[0]["hive_no"] == HIVE
    assert items[0]["hive_status"] == "草稿"
    assert items[0]["detail_allowed"] is False
    detail = moisture_svc.get_item(item_id)
    assert detail["block_code"] == DRAFT_HIVE_NO_REFRACT
    assert detail["detail_allowed"] is False
    summary = moisture_svc.summarize()
    assert summary["blocked_total"] >= 1
    assert summary["official_total"] == summary["total"] - summary["blocked_total"]
    try:
        moisture_svc.update_status(item_id, "已测", "dispatcher")
    except ValueError as e:
        assert getattr(e, "code", "") == DRAFT_HIVE_NO_REFRACT
    else:
        raise AssertionError("草稿蜂群折射行不得落测次")


def test_a_same_hive_single_track_official():
    reset_bench()
    formal_bench()
    first = moisture_svc.create_item({"refract_no": "MR-易武-05-F1", "shift_no": SHIFT_F, "brix": 18.2}, "dispatcher")
    assert first["hive_no"] == HIVE_F
    with __import__("pytest").raises(ValueError) as exc:
        moisture_svc.create_item({"refract_no": "MR-易武-05-F2", "shift_no": SHIFT_B, "brix": 18.4}, "dispatcher")
    assert getattr(exc.value, "code", "") == SINGLE_TRACK
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%'").fetchone()["c"] == 1
