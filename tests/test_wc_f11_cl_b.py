# -*- coding: utf-8 -*-
"""折射席五检 · B 席：蜂群册认草稿、蜂群详情对建档徽章（非采蜜开班）、齐套灯不得涂绿。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("WAXCOMB_DATA", str(ROOT / ".testdata_f11"))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import harvest_svc, hive_svc  # noqa: E402
from services.policy import DRAFT_HIVE_NO_REFRACT, REGISTERED_NO_ROLLBACK  # noqa: E402
from services.wax_rules import readiness_from_snapshot  # noqa: E402

HIVE = "HV-易武-05"
HIVE_F = "HV-易武-05-F"
HIVE_R = "HV-易武-05-R"


def reset_bench() -> None:
    seed_data()
    ensure_db()
    with connect() as conn:
        conn.execute("DELETE FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM harvest_shift WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM hive_registry WHERE hive_no LIKE 'HV-易武-05%'")
        conn.commit()


def bench(hive_no: str, status: str, shift_status: str = "待开") -> dict:
    hive = hive_svc.create_item(
        {"hive_no": hive_no, "yard": "易武台", "frames": 20, "status": status}, "dispatcher"
    )
    harvest_svc.create_item(
        {"shift_no": "SH-易武-05-" + hive_no[-2:], "hive_no": hive_no, "target_baum": 42.0, "status": shift_status},
        "dispatcher",
    )
    return hive


def test_b_hive_registry_recognizes_draft_and_badge_is_registration_not_shift():
    reset_bench()
    draft = bench(HIVE, "草稿", "采蜜中")
    listed = [r for r in hive_svc.list_items(1000) if r["hive_no"] == HIVE][0]
    assert listed["registered"] is False
    assert listed["registration_badge"] == "未建档"
    assert listed["can_refract"] is False
    assert listed["refract_block_code"] == DRAFT_HIVE_NO_REFRACT
    assert "草稿蜂群禁开水分折射" in listed["refract_block_reason"]

    detail = hive_svc.get_item(draft["id"])
    assert detail["registration_badge"] == "未建档"
    assert detail["can_refract"] is False
    # 采蜜开班与折射两盏灯分开；徽章只看建档，不由采蜜中反推
    assert detail["can_open_harvest"] is False
    assert detail["registration_badge"] == "未建档"

    formal = bench(HIVE_F, "正式")
    fdetail = hive_svc.get_item(formal["id"])
    assert fdetail["registered"] is True
    assert fdetail["registration_badge"] == "已建档"
    assert fdetail["can_refract"] is True
    assert fdetail["refract_block_code"] is None
    assert fdetail["can_open_harvest"] is True

    rest = bench(HIVE_R, "休蜂")
    rest_listed = [r for r in hive_svc.list_items(1000) if r["hive_no"] == HIVE_R][0]
    assert rest_listed["registered"] is True
    assert rest_listed["registration_badge"] == "已建档"
    assert rest_listed["can_open_harvest"] is False
    assert rest_listed["can_refract"] is True


def test_b_hive_promotion_stamps_and_rollback_is_refused():
    reset_bench()
    draft = bench(HIVE, "草稿")
    hive_svc.update_status(draft["id"], "正式", "dispatcher")
    promoted = hive_svc.get_item(draft["id"])
    assert promoted["registration_badge"] == "已建档"
    assert promoted["can_refract"] is True
    import pytest
    with pytest.raises(ValueError) as exc:
        hive_svc.update_status(draft["id"], "草稿", "dispatcher")
    assert getattr(exc.value, "code", "") == REGISTERED_NO_ROLLBACK
    after = hive_svc.get_item(draft["id"])
    assert after["status"] == "正式"
    assert after["registration_badge"] == "已建档"

    hive_svc.update_status(draft["id"], "休蜂", "dispatcher")
    resting = hive_svc.get_item(draft["id"])
    assert resting["registration_badge"] == "已建档"
    assert resting["can_refract"] is True


def test_b_readiness_lamp_never_paints_draft_or_missing_hive_green():
    reset_bench()
    draft = bench(HIVE, "草稿", "采蜜中")
    draft_row = hive_svc.get_item(draft["id"])
    snap = {"shift_no": "SH-易武-05-05", "hive": {k: draft_row.get(k) for k in ("id", "hive_no", "status", "registered_at")}}
    readiness = readiness_from_snapshot(snap)
    refract = [c for c in readiness["checks"] if c["code"] == "refract"][0]
    assert refract["ok"] is False
    assert "草稿蜂群禁开水分折射" in refract["detail"]
    assert readiness["blocked_count"] >= 1

    missing = readiness_from_snapshot({"shift_no": "SH-易武-05-X", "hive": None})
    refract_missing = [c for c in missing["checks"] if c["code"] == "refract"][0]
    assert refract_missing["ok"] is False
    assert "未建档" in refract_missing["detail"]

    formal = bench(HIVE_F, "正式")
    formal_row = hive_svc.get_item(formal["id"])
    snap2 = {"shift_no": "SH-易武-05-05", "hive": {k: formal_row.get(k) for k in ("id", "hive_no", "status", "registered_at")}}
    readiness2 = readiness_from_snapshot(snap2)
    refract2 = [c for c in readiness2["checks"] if c["code"] == "refract"][0]
    assert refract2["ok"] is True
