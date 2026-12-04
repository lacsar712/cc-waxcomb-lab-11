# -*- coding: utf-8 -*-
"""race_wc_moist_11：HV-易武-05 两席抢开折射（已登记脚本，供手工/CI 并发复跑）。"""
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("WAXCOMB_DATA", str(ROOT / ".testdata_race11"))

from db import connect, ensure_db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import harvest_svc, hive_svc, moisture_svc  # noqa: E402

HIVE = "HV-易武-05-RACE"
SHIFTS = ("SH-易武-05-RA", "SH-易武-05-RB")


def prepare() -> None:
    seed_data()
    ensure_db()
    with connect() as conn:
        conn.execute("DELETE FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM harvest_shift WHERE shift_no LIKE 'SH-易武-05%'")
        conn.execute("DELETE FROM hive_registry WHERE hive_no LIKE 'HV-易武-05%'")
        conn.commit()
    hive_svc.create_item(
        {"hive_no": HIVE, "yard": "易武台", "frames": 20, "status": "正式", "note": "race_wc_moist_11"},
        "dispatcher",
    )
    for sno in SHIFTS:
        harvest_svc.create_item(
            {"shift_no": sno, "hive_no": HIVE, "target_baum": 42.0, "status": "待开"},
            "dispatcher",
        )


def main() -> int:
    prepare()
    barrier = threading.Barrier(2)
    out: dict[str, str] = {}

    def seat(name: str, shift_no: str) -> None:
        try:
            barrier.wait(timeout=5)
            moisture_svc.create_item(
                {"refract_no": "MR-RACE-" + name, "shift_no": shift_no, "brix": 18.2},
                "dispatcher-" + name,
            )
            out[name] = "ok"
        except ValueError as e:
            out[name] = "blocked:" + getattr(e, "code", "") + ":" + str(e)

    t1 = threading.Thread(target=seat, args=("A", SHIFTS[0]))
    t2 = threading.Thread(target=seat, args=("B", SHIFTS[1]))
    t1.start(); t2.start(); t1.join(); t2.join()

    with connect() as conn:
        rows = conn.execute(
            "SELECT shift_no, COUNT(*) c FROM moisture_refract WHERE shift_no LIKE 'SH-易武-05%' GROUP BY shift_no"
        ).fetchall()
    print("seat A:", out.get("A"))
    print("seat B:", out.get("B"))
    print("rows:", [(r["shift_no"], r["c"]) for r in rows])
    total = sum(r["c"] for r in rows)
    if total != 1 or sum(1 for v in out.values() if v == "ok") != 1:
        print("FAIL: 同群折射未收单轨")
        return 1
    print("PASS: 单轨落成，另一席落拦阻码")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
