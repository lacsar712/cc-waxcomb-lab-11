# -*- coding: utf-8 -*-
"""折射席五检 · C 席：同群两席并发开折射，只许一轨落成，另一席必落拦阻码。"""
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("WAXCOMB_DATA", str(ROOT / ".testdata_f11"))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import harvest_svc, hive_svc, moisture_svc  # noqa: E402
from services.policy import SINGLE_TRACK  # noqa: E402

HIVE = "HV-易武-05-RACE"
SHIFT_A = "SH-易武-05-RA"
SHIFT_B = "SH-易武-05-RB"


def reset_bench() -> None:
    seed_data()
    ensure_db()
    with connect() as conn:
        conn.execute("DELETE FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM harvest_shift WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM hive_registry WHERE hive_no LIKE 'HV-易武-05%'")
        conn.commit()


def formal_bench() -> None:
    hive_svc.create_item(
        {"hive_no": HIVE, "yard": "易武台", "frames": 20, "status": "正式", "note": "并发滴定"},
        "dispatcher",
    )
    for sno in (SHIFT_A, SHIFT_B):
        harvest_svc.create_item(
            {"shift_no": sno, "hive_no": HIVE, "target_baum": 42.0, "status": "待开"},
            "dispatcher",
        )


def run_two_seats() -> list:
    barrier = threading.Barrier(2)
    results: dict[str, dict] = {}

    def seat(name: str, shift_no: str) -> None:
        try:
            barrier.wait(timeout=5)
            item = moisture_svc.create_item(
                {"refract_no": "MR-易武-05-" + name, "shift_no": shift_no, "brix": 18.2},
                "dispatcher-" + name,
            )
            results[name] = {"ok": True, "item": item}
        except ValueError as e:
            results[name] = {"ok": False, "code": getattr(e, "code", ""), "msg": str(e)}
        except Exception as e:  # noqa: BLE001
            results[name] = {"ok": False, "code": "OTHER", "msg": repr(e)}

    t1 = threading.Thread(target=seat, args=("A", SHIFT_A))
    t2 = threading.Thread(target=seat, args=("B", SHIFT_B))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)
    assert not t1.is_alive() and not t2.is_alive(), "并发席位未在时限内返回"
    return [results.get("A"), results.get("B")]


def test_c_two_concurrent_seats_never_both_succeed():
    reset_bench()
    formal_bench()
    before = moisture_svc.summarize()["official_total"]
    outcomes = run_two_seats()
    successes = [o for o in outcomes if o and o.get("ok")]
    blocked = [o for o in outcomes if o and not o.get("ok")]
    assert len(successes) == 1, f"同群折射双落：{outcomes}"
    assert len(blocked) == 1, f"预期恰好一席被拦：{outcomes}"
    assert blocked[0].get("code") == SINGLE_TRACK, f"拦阻码不对：{blocked[0]}"
    with connect() as conn:
        rows = conn.execute("SELECT COUNT(*) c FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%'").fetchone()["c"]
    assert rows == 1
    assert moisture_svc.summarize()["official_total"] == before + 1


def test_c_draft_hive_concurrent_seats_both_blocked_no_rows():
    reset_bench()
    baseline = moisture_svc.summarize()["official_total"]
    hive_svc.create_item(
        {"hive_no": HIVE, "yard": "易武台", "frames": 20, "status": "草稿", "note": "并发草稿"},
        "dispatcher",
    )
    for sno in (SHIFT_A, SHIFT_B):
        harvest_svc.create_item(
            {"shift_no": sno, "hive_no": HIVE, "target_baum": 42.0, "status": "待开"},
            "dispatcher",
        )
    outcomes = run_two_seats()
    assert all(o and not o.get("ok") for o in outcomes), f"草稿蜂群不得落测：{outcomes}"
    assert all(o.get("code") == "DRAFT_HIVE_NO_REFRACT" for o in outcomes), outcomes
    with connect() as conn:
        rows = conn.execute("SELECT COUNT(*) c FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%'").fetchone()["c"]
    assert rows == 0
    assert moisture_svc.summarize()["official_total"] == baseline
