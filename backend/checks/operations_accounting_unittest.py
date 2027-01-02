"""Standalone unittest suite for Well Operations hours accounting, workflow & UX fixes.

Run from repo root without pytest:
    PYTHONPATH=backend python -m unittest discover -s backend/checks -p "*unittest.py" -v
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

_TMP_DIR = Path(tempfile.mkdtemp(prefix="ws_ops_check_"))
_DB_FILE = _TMP_DIR / "ops_check.sqlite3"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_DB_FILE}")
os.environ.setdefault("SECRET_KEY", "test-only-secret-do-not-deploy-12345")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import JSON, select  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.version import API_VERSION  # noqa: E402
from app.domain.operations import accounting, durations, milestone, schedule, sequence  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditLog, Organization, Role, User  # noqa: E402
from app.models.master_data import Activity, HoleSection, Phase  # noqa: E402
from app.models.operations import (  # noqa: E402
    OpsActivityBlock,
    OpsCause,
    OpsDailyReport,
    OpsDailyReportRevision,
    OpsDailyReportRevisionBlock,
    OpsOperation,
    OpsSubPhase,
)
from app.models.rig_well import Block, Rig, Well  # noqa: E402
from app.services.operations import openwells  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
OPS = "/api/v1/operations"


def _reset_and_seed() -> dict:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        org = Organization(slug="north", name="North Energy")
        db.add(org)
        db.flush()
        owner_role = Role(organization_id=org.id, name="Owner", is_owner=True)
        user = User(
            organization_id=org.id,
            email="owner@example.com",
            full_name="Test Owner",
            password_hash=hash_password("correct-password-123"),
            roles=[owner_role],
        )
        db.add(user)
        rig = Rig(organization_id=org.id, rig_code="RIG-1", rig_name="Rig One")
        blk = Block(organization_id=org.id, block_code="BLK-1", block_name="Block One")
        db.add_all([rig, blk])
        db.flush()
        well = Well(
            organization_id=org.id, well_code="W-101", well_name="Well 101",
            rig_id=rig.id, block_id=blk.id, well_location="Onshore", objective="Development",
            config_status="configured", status="active",
            completion_config_status="configured", completion_status="active",
        )
        well2 = Well(
            organization_id=org.id, well_code="W-102", well_name="Well 102",
            rig_id=rig.id, block_id=blk.id, well_location="Onshore", objective="Development",
            config_status="configured", status="active",
            completion_config_status="configured", completion_status="active",
        )
        db.add_all([well, well2])
        hs = HoleSection(organization_id=org.id, section_code="1225", section_name='12-1/4"')
        ph = Phase(organization_id=org.id, phase_code="DRL", phase_name="Drilling")
        db.add_all([hs, ph])
        db.flush()
        sp = OpsSubPhase(organization_id=org.id, sub_phase_code="ROT", sub_phase_name="Rotating", phase_id=ph.id)
        act_planned = Activity(
            organization_id=org.id,
            activity_code="A01",
            activity_name="Drill ahead",
            activity_type="Planned",
        )
        act_upa = Activity(
            organization_id=org.id,
            activity_code="A02",
            activity_name="Wiper trip",
            activity_type="UPA",
        )
        act_npt = Activity(
            organization_id=org.id,
            activity_code="A03",
            activity_name="Rig repair",
            activity_type="NPT",
        )
        op = OpsOperation(organization_id=org.id, operation_code="02", operation_name="Drilling")
        cause = OpsCause(organization_id=org.id, cause_code="EQP", cause_name="Equipment")
        db.add_all([sp, act_planned, act_upa, act_npt, op, cause])
        db.commit()
        return {
            "org_id": org.id,
            "rig_id": rig.id,
            "well_id": well.id,
            "well2_id": well2.id,
            "hs_id": hs.id,
            "ph_id": ph.id,
            "sp_id": sp.id,
            "act_planned_id": act_planned.id,
            "act_upa_id": act_upa.id,
            "act_npt_id": act_npt.id,
            "op_id": op.id,
            "cause_code": cause.cause_code,
        }


def _block(seed: dict, start_iso: str, end_iso: str, kind: str = "Planned", alloc: str = "PT", **extra) -> dict:
    act_map = {
        "Planned": seed["act_planned_id"],
        "UPA": seed["act_upa_id"],
        "NPT": seed["act_npt_id"],
    }
    a = datetime.fromisoformat(start_iso)
    z = datetime.fromisoformat(end_iso)
    base = {
        "started_at": start_iso,
        "ended_at": end_iso,
        "duration_minutes": max(0, int((z - a).total_seconds() // 60)),
        "hole_section_id": seed["hs_id"],
        "phase_id": seed["ph_id"],
        "sub_phase_id": seed["sp_id"],
        "activity_id": act_map[kind],
        "classification": kind,
        "allocation": alloc,
        "is_productive": alloc in ("PT", "SP"),
        "operation_id": seed["op_id"],
        "cause_code": seed["cause_code"] if (kind in ("UPA", "NPT") or alloc in ("UPA", "NPT")) else "",
        "responsible_party": "Rig contractor" if (kind in ("UPA", "NPT") or alloc in ("UPA", "NPT")) else "",
        "narrative": f"{kind} / {alloc} work",
        "reason": "Equipment fault" if (kind == "NPT" or alloc == "NPT") else ("Extra trip" if (kind == "UPA" or alloc == "UPA") else ""),
        "review_state": "accepted",
    }
    base.update(extra)
    return base


class DomainAccountingTests(unittest.TestCase):
    def test_hamilton_reconciliation_and_tie_break(self):
        # Equal 8h slices: 480 / 1440 = 0.33333... -> canonical order PT gets 0.334
        tot_d, d = accounting.reconcile_days({"PT": 480, "UPA": 480, "NPT": 480}, ("PT", "UPA", "NPT"))
        self.assertEqual(tot_d, Decimal("1.000"))
        self.assertEqual(d["PT"] + d["UPA"] + d["NPT"], Decimal("1.000"))
        self.assertEqual(d["PT"], Decimal("0.334"))
        self.assertEqual(d["UPA"], Decimal("0.333"))
        self.assertEqual(d["NPT"], Decimal("0.333"))

        # Equal remainders, larger minute count wins: 20/80/20 min (sum = 120 min = 2.000 h)
        tot_h, h = accounting.reconcile_hours({"PT": 20, "UPA": 80, "NPT": 20}, ("PT", "UPA", "NPT"))
        self.assertEqual(tot_h, Decimal("2.000"))
        self.assertEqual(h["PT"] + h["UPA"] + h["NPT"], Decimal("2.000"))
        self.assertEqual(h["UPA"], Decimal("1.334"))

    def test_dual_axis_and_legacy_sp(self):
        blocks = [
            SimpleNamespace(duration_minutes=600, classification="Planned", allocation="PT", is_productive=True, slow_progress_minutes=90, slow_progress_hours=Decimal("1.5")),
            SimpleNamespace(duration_minutes=120, classification="Planned", allocation="SP", is_productive=True, slow_progress_minutes=0, slow_progress_hours=Decimal("0")),
            SimpleNamespace(duration_minutes=180, classification="Planned", allocation="UPA", is_productive=False, slow_progress_minutes=0, slow_progress_hours=Decimal("0")),
            SimpleNamespace(duration_minutes=540, classification="NPT", allocation="NPT", is_productive=False, slow_progress_minutes=0, slow_progress_hours=Decimal("0")),
        ]
        tb = accounting.summarise_blocks(blocks)
        self.assertEqual(tb.logged_minutes, 1440)
        # Allocation axis: legacy SP (120) folds into PT -> 720
        self.assertEqual((tb.pt_minutes, tb.alloc_upa_minutes, tb.alloc_npt_minutes), (720, 180, 540))
        self.assertEqual(tb.legacy_sp_minutes, 120)
        self.assertEqual(tb.sp_minutes, 210)  # 90 explicit + 120 legacy SP, non-additive subset of PT
        # Activity-type axis: Planned 900, UPA 0, NPT 540
        self.assertEqual((tb.planned_minutes, tb.upa_minutes, tb.npt_minutes), (900, 0, 540))

    def test_pairing_validation(self):
        # Contradictory pairs per approved decision 1 & codeCriteria.ts
        self.assertTrue(accounting.pairing_problem("Planned", "NPT"))
        self.assertTrue(accounting.pairing_problem("NPT", "PT"))
        self.assertFalse(accounting.pairing_problem("Planned", "PT"))
        self.assertFalse(accounting.pairing_problem("Planned", "UPA"))
        self.assertFalse(accounting.pairing_problem("UPA", "UPA"))
        self.assertFalse(accounting.pairing_problem("NPT", "NPT"))

    def test_sp_is_label_only_in_sequence_and_milestone(self):
        plan_open = [sequence.PlanRow(item_id="c1", sequence_no=1, planned_hours=Decimal("24.000"))]
        plan_closed = [
            sequence.PlanRow(
                item_id="c1", sequence_no=1, planned_hours=Decimal("24.000"),
                closed_at=datetime(2026, 3, 2, 23, 0, tzinfo=UTC),
            )
        ]
        # Closed code with 20h actual (4h SP subset) -> variance must be +4.000, NOT 0.000
        contribs = [
            sequence.Contribution(
                block_id="b1", report_id="r1", report_date="2026-03-02",
                item_id="c1", hours=Decimal("20.000"), allocation="PT",
                confirmed=True, slow_progress_hours=Decimal("4.000"),
            )
        ]
        led = sequence.build_ledger(plan_closed, contribs)
        self.assertEqual(led.codes[0].variance_hours, Decimal("4.000"))
        self.assertEqual(led.totals.realised_variance, Decimal("4.000"))
        self.assertEqual(led.totals.slow_progress_hours, Decimal("4.000"))

        # Open code -> variance strictly None even with SP
        led_open = sequence.build_ledger(plan_open, contribs)
        self.assertIsNone(led_open.codes[0].variance_hours)

        # Milestone-first lead/lag: SP is label-only, NOT deducted from planned side
        ms_reading = milestone.compute_lead_lag(
            led,
            origin=datetime(2026, 3, 1, 23, 0, tzinfo=UTC),
            period_end=datetime(2026, 3, 2, 23, 0, tzinfo=UTC),
        )
        # Planned considered = 24, actual elapsed = 24 -> lead = 0.000 (NOT -4.000!)
        self.assertEqual(ms_reading.planned_considered, Decimal("24.000"))
        self.assertEqual(ms_reading.planned_adjusted, Decimal("24.000"))
        self.assertEqual(ms_reading.slow_progress_hours, Decimal("4.000"))
        self.assertEqual(ms_reading.lead_hours, Decimal("0.000"))

    def test_schedule_origin_milestone_first(self):
        start = datetime(2026, 3, 1, 5, 0, tzinfo=UTC)
        end = start + timedelta(days=2, hours=12)
        days, basis = schedule.elapsed_from(
            planned_start_at=start - timedelta(days=1),
            origin_at=start,
            scope="drilling",
            as_of=end,
        )
        self.assertEqual(days, Decimal("2.500"))
        self.assertEqual(basis, schedule.BASIS_ACTUAL_DAYS)
        # Without milestone, planned_start_at or first_period_start is fallback (DFS removed)
        days_none, basis_none = schedule.elapsed_from(
            planned_start_at=None, scope="drilling", as_of=end,
        )
        self.assertIsNone(days_none)
        self.assertEqual(basis_none, "")

    def test_split_interval_across_boundaries(self):
        # WAT = UTC+1; boundary 06:00 WAT = 05:00 UTC
        # Interval 04:00–09:00 WAT on 2026-03-03 -> belongs to report_date 2026-03-02 (04–06) and 2026-03-03 (06–09)
        a = datetime(2026, 3, 3, 3, 0, tzinfo=UTC)
        z = datetime(2026, 3, 3, 8, 0, tzinfo=UTC)
        slices = accounting.split_interval_across_boundaries(a, z, 6, "Africa/Lagos")
        self.assertEqual(len(slices), 2)
        self.assertEqual(slices[0][0], date(2026, 3, 2))
        self.assertEqual(accounting.exact_interval_minutes(slices[0][1], slices[0][2]), 120)
        self.assertEqual(slices[1][0], date(2026, 3, 3))
        self.assertEqual(accounting.exact_interval_minutes(slices[1][1], slices[1][2]), 180)

    def test_openwells_boundary_aware_clock(self):
        import inspect
        sig = inspect.signature(openwells.parse_pdf)
        self.assertIn("day_boundary_hour", sig.parameters)
        self.assertTrue(durations.closes_printed_day(1439, 1440))
        self.assertFalse(durations.closes_printed_day(1440, 1440))

    def test_contracts_version_inventory_and_zero_json_cols(self):
        api_ts = (REPO_ROOT / "frontend/src/lib/api.ts").read_text(encoding="utf-8")
        # Hours accounting shipped in 0.44.0. Later releases still need matching contracts.
        self.assertRegex(API_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertGreaterEqual(tuple(map(int, API_VERSION.split("."))), (0, 44, 0))
        self.assertIn(f"export const REQUIRED_API_VERSION = '{API_VERSION}'", api_ts.splitlines())

        inv = json.loads((REPO_ROOT / "docs/SECURITY_ROUTE_INVENTORY.json").read_text(encoding="utf-8"))
        self.assertEqual(inv.get("violations", []), [])
        paths = {(r["method"], r["path"]) for r in inv["routes"]}
        self.assertIn(("GET", "/api/v1/operations/reports/{report_id}/revisions"), paths)

        for model in (OpsDailyReportRevision, OpsDailyReportRevisionBlock):
            for col in model.__table__.columns:
                self.assertNotIsInstance(col.type, JSON, f"JSON column forbidden: {model.__name__}.{col.name}")

    def test_alembic_round_trip_and_clamp(self):
        scratch = _TMP_DIR / "alembic_rt.sqlite3"
        env = {**os.environ, "DATABASE_URL": f"sqlite:///{scratch}"}
        for args in (["upgrade", "head"], ["downgrade", "-1"], ["upgrade", "head"]):
            res = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=str(REPO_ROOT / "backend"), env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"alembic {args} failed:\n{res.stdout}\n{res.stderr}")


class ApiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.seed = _reset_and_seed()
        self.client = TestClient(app)
        self.client.__enter__()
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"organization": "north", "email": "owner@example.com", "password": "correct-password-123"},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.h = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def _create_report(self, well_id=None, scope="drilling", report_date="2026-03-02", report_type="DDR"):
        r = self.client.post(
            f"{OPS}/reports",
            headers=self.h,
            json={
                "well_id": well_id or self.seed["well_id"],
                "rig_id": self.seed["rig_id"],
                "scope": scope,
                "report_date": report_date,
                "report_type": report_type,
            },
        )
        self.assertIn(r.status_code, (200, 201), r.text)
        return r.json()

    def _save(self, rep: dict, blocks: list[dict], **report_patch):
        numbered = [{**b, "sequence_no": b.get("sequence_no", i)} for i, b in enumerate(blocks, 1)]
        return self.client.put(
            f"{OPS}/reports/{rep['id']}",
            headers=self.h,
            json={
                "expected_updated_at": rep["updated_at"],
                "confirm_review": True,
                "report": report_patch,
                "blocks": numbered,
            },
        )

    def _settings_payload(self, **overrides):
        cur = self.client.get(f"{OPS}/settings", headers=self.h).json()
        for drop in ("id", "organization_id", "created_at", "updated_at", "updated_by"):
            cur.pop(drop, None)
        cur.update(overrides)
        return cur

    def test_settings_24h_cap(self):
        bad = self.client.put(f"{OPS}/settings", headers=self.h, json=self._settings_payload(max_daily_hours=25))
        self.assertEqual(bad.status_code, 422, bad.text)
        ok = self.client.put(f"{OPS}/settings", headers=self.h, json=self._settings_payload(max_daily_hours=24, day_boundary_hour=6))
        self.assertEqual(ok.status_code, 200, ok.text)

    def test_pairing_blocked_on_save_and_sp_whole_minutes_and_clear(self):
        # Create an active plan item so slow progress can be assigned to a sequenced PT line
        plan_r = self.client.post(
            f"{OPS}/plans",
            headers=self.h,
            json={"well_id": self.seed["well_id"], "scope": "drilling", "label": "SP-Plan"},
        )
        self.assertIn(plan_r.status_code, (200, 201), plan_r.text)
        plan_id = plan_r.json()["id"]
        self.assertEqual(
            self.client.put(
                f"{OPS}/plans/{plan_id}/items",
                headers=self.h,
                json=[{"sequence_no": 1, "description": "Drill ahead", "planned_hours": "24"}],
            ).status_code,
            200,
        )
        self.assertEqual(self.client.post(f"{OPS}/plans/{plan_id}/activate", headers=self.h).status_code, 200)
        from app.models.operations import OpsPlanItem
        with SessionLocal() as db:
            sp_item_id = db.scalar(select(OpsPlanItem.id).where(OpsPlanItem.plan_version_id == plan_id))

        rep = self._create_report()
        # Contradictory pair Planned + NPT -> 422
        bad = self._save(
            rep,
            [_block(self.seed, "2026-03-02T00:00:00+01:00", "2026-03-02T12:00:00+01:00", kind="Planned", alloc="NPT")],
        )
        self.assertEqual(bad.status_code, 422, bad.text)

        # Valid save with SP = 1.5h (90 min) and printed 23:59 close -> normalised to 24:00
        ok = self._save(
            rep,
            [
                _block(
                    self.seed,
                    "2026-03-02T00:00:00+01:00",
                    "2026-03-02T12:00:00+01:00",
                    timeline_plan_item_id=sp_item_id,
                    slow_progress_hours="1.5",
                ),
                _block(self.seed, "2026-03-02T12:00:00+01:00", "2026-03-02T23:59:00+01:00"),
            ],
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        data = ok.json()
        self.assertEqual(data["total_block_minutes"], 1440)
        self.assertEqual(data["unaccounted_minutes"], 0)
        self.assertEqual(data["blocks"][0]["slow_progress_minutes"], 90)
        self.assertTrue(len(data["clock_notes"]) >= 1)

        # Clear SP -> both minutes=0 and hours=0 (retain block_id so it updates in place)
        cleared = self._save(
            data,
            [
                _block(
                    self.seed,
                    "2026-03-02T00:00:00+01:00",
                    "2026-03-02T12:00:00+01:00",
                    block_id=data["blocks"][0]["id"],
                    timeline_plan_item_id=sp_item_id,
                    slow_progress_hours="0",
                ),
                _block(
                    self.seed,
                    "2026-03-02T12:00:00+01:00",
                    "2026-03-03T00:00:00+01:00",
                    block_id=data["blocks"][1]["id"],
                ),
            ],
        )
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(cleared.json()["blocks"][0]["slow_progress_minutes"], 0)
        self.assertEqual(Decimal(str(cleared.json()["blocks"][0]["slow_progress_hours"])), Decimal("0"))

        # Legacy allocation='SP' in DB folds into PT without error when untouched
        with SessionLocal() as db:
            b = db.scalar(select(OpsActivityBlock).where(OpsActivityBlock.id == cleared.json()["blocks"][0]["id"]))
            b.allocation = "SP"
            db.commit()
        fetched = self.client.get(f"{OPS}/reports/{rep['id']}", headers=self.h).json()
        self.assertEqual(fetched["time_breakdown"]["pt_minutes"], 1440)
        self.assertEqual(fetched["time_breakdown"]["legacy_sp_minutes"], 720)

    def test_submit_concurrency_reopen_revisions_and_system_overrun_reversal(self):
        # Create active plan with 12h activity
        plan_r = self.client.post(
            f"{OPS}/plans",
            headers=self.h,
            json={"well_id": self.seed["well_id"], "scope": "drilling", "label": "P1"},
        )
        self.assertIn(plan_r.status_code, (200, 201), plan_r.text)
        plan = plan_r.json()
        items_r = self.client.put(
            f"{OPS}/plans/{plan['id']}/items",
            headers=self.h,
            json=[{"sequence_no": 1, "description": "Drill surface hole", "planned_hours": "12", "target_depth_m": 1000}],
        )
        self.assertEqual(items_r.status_code, 200, items_r.text)
        from app.models.operations import OpsPlanItem
        with SessionLocal() as db:
            item_id = db.scalar(select(OpsPlanItem.id).where(OpsPlanItem.plan_version_id == plan["id"]))
        self.assertEqual(self.client.post(f"{OPS}/plans/{plan['id']}/activate", headers=self.h).status_code, 200)

        # Ensure auto_confirm_overrun is enabled
        sr = self.client.put(
            f"{OPS}/settings", headers=self.h, json=self._settings_payload(sequence_auto_confirm_overrun=True)
        )
        self.assertEqual(sr.status_code, 200, sr.text)

        rep = self._create_report()
        saved = self._save(
            rep,
            [
                _block(
                    self.seed,
                    "2026-03-02T00:00:00+01:00",
                    "2026-03-02T16:00:00+01:00",
                    timeline_plan_item_id=item_id,
                    depth_from_m="100",
                    depth_to_m="200",
                ),
                _block(self.seed, "2026-03-02T16:00:00+01:00", "2026-03-03T00:00:00+01:00", kind="UPA", alloc="UPA"),
            ],
            operation_summary="Rev 1 summary",
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        saved_j = saved.json()

        # Verify sequence was auto-assigned; set milestone so submit readiness passes cleanly
        self.assertEqual(saved_j["blocks"][0]["timeline_plan_item_id"], item_id)
        ms_r = self.client.put(
            f"{OPS}/reports/{rep['id']}/milestone",
            headers=self.h,
            json={"scope": "drilling", "origin_at": "2026-03-02T00:00:00+01:00", "origin_label": "Spud"},
        )
        saved_j = self.client.get(f"{OPS}/reports/{rep['id']}", headers=self.h).json()

        # Stale expected_updated_at -> 409
        stale = self.client.post(
            f"{OPS}/reports/{rep['id']}/submit",
            headers=self.h,
            json={"expected_updated_at": "2020-01-01T00:00:00Z"},
        )
        self.assertEqual(stale.status_code, 409, stale.text)

        # Fresh submit -> succeeds and auto-closes overrunning sequence with closed_by_report_id
        self.assertEqual(ms_r.status_code, 200, ms_r.text)
        sub = self.client.post(
            f"{OPS}/reports/{rep['id']}/submit",
            headers=self.h,
            json={"expected_updated_at": saved_j["updated_at"]},
        )
        self.assertEqual(sub.status_code, 200, sub.text)
        self.assertEqual(sub.json()["status"], "submitted")
        with SessionLocal() as db:
            item_after_sub = db.get(OpsPlanItem, item_id)
            self.assertEqual(item_after_sub.close_source, "system-overrun")
            self.assertEqual(item_after_sub.closed_by_report_id, rep["id"])

        # Reopen -> immutable revision 1 snapshot recorded, report id stable, system-overrun reversed
        reopened = self.client.post(
            f"{OPS}/reports/{rep['id']}/reopen",
            headers=self.h,
            json={"remarks": "Fix over-logged drilling hours"},
        )
        self.assertEqual(reopened.status_code, 200, reopened.text)
        rj = reopened.json()
        self.assertEqual(rj["id"], rep["id"])
        self.assertEqual(rj["status"], "draft")
        self.assertEqual(rj["revision_count"], 1)

        revs = self.client.get(f"{OPS}/reports/{rep['id']}/revisions", headers=self.h)
        self.assertEqual(revs.status_code, 200, revs.text)
        rev_list = revs.json()
        self.assertEqual(len(rev_list), 1)
        self.assertEqual(rev_list[0]["revision_no"], 1)
        self.assertEqual(rev_list[0]["status_snapshot"], "submitted")
        self.assertEqual(rev_list[0]["operation_summary"], "Rev 1 summary")
        self.assertEqual(rev_list[0]["reopen_reason"], "Fix over-logged drilling hours")
        self.assertEqual(len(rev_list[0]["blocks"]), 2)

        # Check item closed_at is None (system-overrun reversed when report reopened)
        from app.models.operations import OpsPlanItem
        with SessionLocal() as db:
            item_row = db.get(OpsPlanItem, item_id)
            self.assertIsNone(item_row.closed_at)
            self.assertIsNone(item_row.closed_by_report_id)

        # Check review_timeline allows rejected, supports 4->5 override, and keeps variance_hours=None
        b0_id = rj["blocks"][0]["id"]
        rt = self.client.post(
            f"{OPS}/reports/{rep['id']}/timeline-review",
            headers=self.h,
            json={
                "review_state": "rejected",
                "note": "Rechecking actual hours",
                "hours": [{"block_id": b0_id, "actual_hours": "18"}],
            },
        )
        self.assertEqual(rt.status_code, 200, rt.text)
        self.assertIsNone(rt.json().get("variance_hours"))

        # Empty-body submit (backward compatibility) + second reopen -> revision_no=2
        sub2 = self.client.post(f"{OPS}/reports/{rep['id']}/submit", headers=self.h)
        self.assertEqual(sub2.status_code, 200, sub2.text)
        reopened2 = self.client.post(
            f"{OPS}/reports/{rep['id']}/reopen",
            headers=self.h,
            json={"remarks": "Second correction pass"},
        )
        self.assertEqual(reopened2.status_code, 200, reopened2.text)
        revs2 = self.client.get(f"{OPS}/reports/{rep['id']}/revisions", headers=self.h).json()
        self.assertEqual([r["revision_no"] for r in revs2], [2, 1])

    def test_cross_boundary_split_and_quarantine(self):
        # Create an active plan and assign block 0 so SP & cross-boundary split can be tested together
        p_r = self.client.post(
            f"{OPS}/plans", headers=self.h,
            json={"well_id": self.seed["well_id"], "scope": "drilling", "label": "Split-Plan"},
        )
        self.assertIn(p_r.status_code, (200, 201), p_r.text)
        p_id = p_r.json()["id"]
        self.client.put(f"{OPS}/plans/{p_id}/items", headers=self.h, json=[{"sequence_no": 1, "description": "Drill ahead", "planned_hours": "24"}])
        self.client.post(f"{OPS}/plans/{p_id}/activate", headers=self.h)
        from app.models.operations import OpsPlanItem
        with SessionLocal() as db:
            p_item_id = db.scalar(select(OpsPlanItem.id).where(OpsPlanItem.plan_version_id == p_id))

        # Day boundary 00:00 WAT. Report 1 on 2026-03-02, spill into 2026-03-03
        r1 = self._create_report(report_date="2026-03-02")
        # A second editor has an empty March 3 destination open before transfer.
        r2_stale_view = self._create_report(report_date="2026-03-03")
        saved = self._save(
            r1,
            [
                _block(
                    self.seed,
                    "2026-03-02T20:00:00+01:00",
                    "2026-03-03T04:00:00+01:00",
                    timeline_plan_item_id=p_item_id,
                    depth_from_m="500",
                    depth_to_m="580",
                    rotating_hours="4",
                    slow_progress_hours="1",
                )
            ],
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        sj = saved.json()
        self.assertTrue(len(sj["blocks"]) == 1)
        self.assertEqual(sj["blocks"][0]["duration_minutes"], 240)
        self.assertEqual(sj["blocks"][0]["split_part"], 1)
        self.assertEqual(sj["blocks"][0]["split_count"], 2)
        gid = sj["blocks"][0]["split_group_id"]
        self.assertIsNotNone(gid)

        # Day 2 draft auto-created with part 2 and ZERO duplicated footage/rotating/SP
        with SessionLocal() as db:
            r2 = db.scalar(
                select(OpsDailyReport).where(
                    OpsDailyReport.well_id == self.seed["well_id"],
                    OpsDailyReport.report_date == date(2026, 3, 3),
                )
            )
            self.assertIsNotNone(r2)
            self.assertGreater(
                durations.utc(r2.updated_at),
                durations.utc(datetime.fromisoformat(r2_stale_view["updated_at"].replace("Z", "+00:00"))),
            )
            r2_blocks = list(db.scalars(select(OpsActivityBlock).where(OpsActivityBlock.report_id == r2.id, OpsActivityBlock.is_deleted.is_(False))).all())
            self.assertEqual(len(r2_blocks), 1)
            self.assertEqual(r2_blocks[0].duration_minutes, 240)
            self.assertEqual(r2_blocks[0].split_group_id, gid)
            self.assertEqual(r2_blocks[0].split_part, 2)
            self.assertGreater(r2.updated_at, r2.created_at)
            self.assertIsNone(r2_blocks[0].footage_m)
            self.assertIsNone(r2_blocks[0].rotating_hours)
            self.assertEqual(r2_blocks[0].slow_progress_minutes, 0)
            # Lock r2 as submitted, then save another spill -> must quarantine and NOT mutate r2!
            r2_id = r2.id

        # The old empty-editor stamp cannot overwrite the transferred hours.
        stale_destination_write = self._save(r2_stale_view, [])
        self.assertEqual(stale_destination_write.status_code, 409, stale_destination_write.text)
        with SessionLocal() as db:
            db.get(OpsDailyReport, r2_id).status = "submitted"
            db.commit()

        r1_fresh = self.client.get(f"{OPS}/reports/{r1['id']}", headers=self.h).json()
        saved2 = self._save(
            r1_fresh,
            [
                _block(
                    self.seed,
                    "2026-03-02T22:00:00+01:00",
                    "2026-03-03T06:00:00+01:00",
                    block_id=r1_fresh["blocks"][0]["id"],
                    timeline_plan_item_id=p_item_id,
                    slow_progress_hours="0",
                )
            ],
        )
        self.assertEqual(saved2.status_code, 200, saved2.text)
        self.assertTrue(any("quarantine" in n.lower() for n in saved2.json()["split_notes"]), saved2.json()["split_notes"])
        with SessionLocal() as db:
            r2_blocks_after = list(db.scalars(select(OpsActivityBlock).where(OpsActivityBlock.report_id == r2_id, OpsActivityBlock.is_deleted.is_(False))).all())
            self.assertEqual(len(r2_blocks_after), 1)
            q_logs = list(db.scalars(select(AuditLog).where(AuditLog.action == "quarantine")).all())
            self.assertTrue(len(q_logs) >= 1)

    def test_include_drafts_default_rejected_exclusion_and_scope_sections(self):
        # Drilling confirmed, drilling draft, drilling rejected, completion confirmed
        d_conf = self._create_report(scope="drilling", report_date="2026-03-02")
        self.assertEqual(self._save(d_conf, [_block(self.seed, "2026-03-02T00:00:00+01:00", "2026-03-03T00:00:00+01:00")]).status_code, 200)
        d_draft = self._create_report(scope="drilling", report_date="2026-03-03")
        self.assertEqual(self._save(d_draft, [_block(self.seed, "2026-03-03T00:00:00+01:00", "2026-03-04T00:00:00+01:00")]).status_code, 200)
        d_rej = self._create_report(scope="drilling", report_date="2026-03-04")
        self.assertEqual(self._save(d_rej, [_block(self.seed, "2026-03-04T00:00:00+01:00", "2026-03-05T00:00:00+01:00")]).status_code, 200)
        c_conf = self._create_report(scope="completion", report_date="2026-03-05", report_type="DCR")
        self.assertEqual(self._save(c_conf, [_block(self.seed, "2026-03-05T00:00:00+01:00", "2026-03-05T12:00:00+01:00")]).status_code, 200)
        with SessionLocal() as db:
            db.get(OpsDailyReport, d_conf["id"]).status = "approved"
            db.get(OpsDailyReport, d_rej["id"]).status = "rejected"
            db.get(OpsDailyReport, c_conf["id"]).status = "submitted"
            db.commit()

        # Default /elapsed-days -> confirmed only (24h + 12h = 36h = 1.500 well-scope-days), rejected=1
        ed = self.client.get(f"{OPS}/elapsed-days", headers=self.h, params={"well_id": self.seed["well_id"]})
        self.assertEqual(ed.status_code, 200, ed.text)
        edj = ed.json()
        self.assertFalse(edj["include_drafts"])
        self.assertEqual(edj["kpis"]["total_hours"], 36.0)
        self.assertEqual(edj["kpis"]["total_days"], 1.5)
        self.assertEqual(edj["kpis"]["rejected_reports"], 1)
        self.assertEqual(edj["kpis"]["time_unit_label"], "well-scope-days")
        self.assertEqual(len(edj["scope_sections"]), 2)
        sec_map = {s["scope"]: s for s in edj["scope_sections"]}
        self.assertEqual(sec_map["drilling"]["kpis"]["total_hours"], 24.0)
        self.assertEqual(sec_map["completion"]["kpis"]["total_hours"], 12.0)

        # With include_drafts=true -> +24h = 60h, rejected still excluded
        ed_all = self.client.get(
            f"{OPS}/elapsed-days", headers=self.h, params={"well_id": self.seed["well_id"], "include_drafts": "true"}
        ).json()
        self.assertEqual(ed_all["kpis"]["total_hours"], 60.0)
        self.assertEqual(ed_all["kpis"]["rejected_reports"], 1)

        # Default /summary -> confirmed only, separate scope_sections, rejected_reports=1
        sm = self.client.get(f"{OPS}/summary", headers=self.h, params={"well_id": self.seed["well_id"]})
        self.assertEqual(sm.status_code, 200, sm.text)
        smj = sm.json()
        self.assertFalse(smj["include_drafts"])
        self.assertEqual(smj["rejected_reports"], 1)
        self.assertEqual(smj["time_unit_label"], "well-scope-days")
        self.assertEqual(len(smj["scope_sections"]), 2)
        # Per-scope cum_days: completion activity starts fresh at 0.5, not 1.5
        comp_acts = [a for a in smj["activities"] if a["scope"] == "completion"]
        self.assertEqual(comp_acts[0]["cum_days"], 0.5)

        # Dashboard counts rejected separately and labels well-scope-days when both scopes present
        dash = self.client.get(f"{OPS}/dashboard", headers=self.h).json()
        self.assertEqual(dash["kpis"]["rejected_reports"], 1)
        self.assertEqual(dash["kpis"]["time_unit_label"], "well-scope-days")

    def test_bulk_assign_rules_and_concurrency(self):
        rep = self._create_report()
        saved_r = self._save(
            rep,
            [
                _block(self.seed, "2026-03-02T00:00:00+01:00", "2026-03-02T12:00:00+01:00"),
                _block(self.seed, "2026-03-02T12:00:00+01:00", "2026-03-03T00:00:00+01:00"),
            ],
        )
        self.assertEqual(saved_r.status_code, 200, saved_r.text)
        saved = saved_r.json()
        b0, b1 = saved["blocks"]
        # Reject new allocation='SP' (422)
        bad_sp = self.client.post(
            f"{OPS}/reports/bulk-assign",
            headers=self.h,
            json={"report_ids": [rep["id"]], "block_ids": [b0["id"]], "allocation": "SP"},
        )
        self.assertEqual(bad_sp.status_code, 422, bad_sp.text)
        # Stale expected_updated_at -> 409
        stale = self.client.post(
            f"{OPS}/reports/bulk-assign",
            headers=self.h,
            json={
                "report_ids": [rep["id"]],
                "block_ids": [b0["id"]],
                "allocation": "UPA",
                "expected_updated_at": {rep["id"]: "2020-01-01T00:00:00Z"},
            },
        )
        self.assertEqual(stale.status_code, 409, stale.text)
        # Valid bulk assign on b0 only: metrics must include b1 too (P1 fix!)
        ok = self.client.post(
            f"{OPS}/reports/bulk-assign",
            headers=self.h,
            json={
                "report_ids": [rep["id"]],
                "block_ids": [b0["id"]],
                "activity_id": self.seed["act_npt_id"],
                "allocation": "NPT",
                "cause_code": "EQP",
                "expected_updated_at": {rep["id"]: saved["updated_at"]},
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["changed_count"], 1)
        after = self.client.get(f"{OPS}/reports/{rep['id']}", headers=self.h).json()
        self.assertEqual(after["total_block_minutes"], 1440)
        self.assertFalse(after["blocks"][0]["is_productive"])
        self.assertEqual(after["time_breakdown"]["pt_minutes"], 720)
        self.assertEqual(after["time_breakdown"]["alloc_npt_minutes"], 720)

    def test_remaining_acceptance_cases_and_reject_reversal(self):
        from app.models.operations import OpsPlanItem

        # Case 10: adjacent accepted, 1-min overlap rejected; Case 12: mismatched duration rejected
        r_adj = self._create_report(report_date="2026-04-01")
        ov = self._save(
            r_adj,
            [
                _block(self.seed, "2026-04-01T00:00:00+01:00", "2026-04-01T06:01:00+01:00", sequence_no=1),
                _block(self.seed, "2026-04-01T06:00:00+01:00", "2026-04-01T12:00:00+01:00", sequence_no=2),
            ],
        )
        self.assertEqual(ov.status_code, 409, ov.text)
        bad_dur = _block(self.seed, "2026-04-01T00:00:00+01:00", "2026-04-01T06:00:00+01:00", sequence_no=1)
        bad_dur["duration_minutes"] = 300
        self.assertEqual(self._save(r_adj, [bad_dur]).status_code, 422)

        # Case 3 + 11: 6+3+3 = 12 h (0.5 d), 720 min unaccounted, genuine 23:59 gap NOT normalised
        ok_partial = self._save(
            r_adj,
            [
                _block(self.seed, "2026-04-01T00:00:00+01:00", "2026-04-01T06:00:00+01:00", sequence_no=1),
                _block(self.seed, "2026-04-01T06:00:00+01:00", "2026-04-01T09:00:00+01:00", sequence_no=2, kind="UPA", alloc="UPA", cause_code="EQP"),
                _block(self.seed, "2026-04-01T20:59:00+01:00", "2026-04-01T23:59:00+01:00", sequence_no=3, kind="NPT", alloc="NPT", cause_code="EQP"),
            ],
        )
        self.assertEqual(ok_partial.status_code, 200, ok_partial.text)
        pj = ok_partial.json()
        self.assertEqual(pj["total_block_minutes"], 720)
        self.assertEqual(pj["unaccounted_minutes"], 720)
        self.assertEqual(pj["clock_notes"], [])

        # Case 4: 1+1+1 = 3 h (0.125 d)
        r_3h = self._create_report(report_date="2026-04-02")
        s3 = self._save(
            r_3h,
            [
                _block(self.seed, "2026-04-02T00:00:00+01:00", "2026-04-02T01:00:00+01:00", sequence_no=1),
                _block(self.seed, "2026-04-02T01:00:00+01:00", "2026-04-02T02:00:00+01:00", sequence_no=2, kind="UPA", alloc="UPA", cause_code="EQP"),
                _block(self.seed, "2026-04-02T02:00:00+01:00", "2026-04-02T03:00:00+01:00", sequence_no=3, kind="NPT", alloc="NPT", cause_code="EQP"),
            ],
        )
        self.assertEqual(s3.status_code, 200, s3.text)
        self.assertEqual(s3.json()["time_breakdown"]["logged_days"], 0.125)

        # Case 6: 24 h + 1 min (1441 min) rejected on save
        r_cap = self._create_report(report_date="2026-04-03")
        over_cap = self._save(
            r_cap,
            [],
            period_start_at="2026-04-03T00:00:00+01:00",
            period_end_at="2026-04-04T00:01:00+01:00",
        )
        self.assertEqual(over_cap.status_code, 422, over_cap.text)

        # Case 12 (DMR measurement-only): submits cleanly with 0 blocks when measurements are recorded
        r_dmr = self._create_report(report_date="2026-04-04", report_type="DMR")
        self.assertEqual(self._save(r_dmr, [], operation_summary="Routine mud properties recorded.").status_code, 200)
        dmr_sub = self.client.post(f"{OPS}/reports/{r_dmr['id']}/submit", headers=self.h)
        self.assertEqual(dmr_sub.status_code, 200, dmr_sub.text)

        # Case 7: 11 h SP inside 10 h rejected; Case reject_report reverses system-overrun
        p_r = self.client.post(f"{OPS}/plans", headers=self.h, json={"well_id": self.seed["well_id"], "scope": "drilling", "label": "Rej-Plan"})
        self.assertIn(p_r.status_code, (200, 201), p_r.text)
        p_id = p_r.json()["id"]
        self.client.put(f"{OPS}/plans/{p_id}/items", headers=self.h, json=[{"sequence_no": 1, "description": "Drill ahead", "planned_hours": "6"}])
        self.client.post(f"{OPS}/plans/{p_id}/activate", headers=self.h)
        with SessionLocal() as db:
            p_item_id = db.scalar(select(OpsPlanItem.id).where(OpsPlanItem.plan_version_id == p_id))
        r_sp = self._create_report(report_date="2026-04-05")
        bad_sp = self._save(
            r_sp,
            [_block(self.seed, "2026-04-05T00:00:00+01:00", "2026-04-05T10:00:00+01:00", sequence_no=1, timeline_plan_item_id=p_item_id, slow_progress_hours="11")],
        )
        self.assertEqual(bad_sp.status_code, 422, bad_sp.text)
        # Submit 24 h (over 6 h plan) then reject -> system-overrun reversed
        r_ovr = self._save(
            r_sp,
            [_block(self.seed, "2026-04-05T00:00:00+01:00", "2026-04-06T00:00:00+01:00", sequence_no=1, timeline_plan_item_id=p_item_id)],
        )
        self.assertEqual(r_ovr.status_code, 200, r_ovr.text)
        self.assertEqual(self.client.post(f"{OPS}/reports/{r_sp['id']}/submit", headers=self.h).status_code, 200)
        with SessionLocal() as db:
            self.assertEqual(db.get(OpsPlanItem, p_item_id).close_source, "system-overrun")
        rej = self.client.post(f"{OPS}/reports/{r_sp['id']}/reject", headers=self.h, json={"reason": "Reject over-logged test day"})
        self.assertEqual(rej.status_code, 200, rej.text)
        with SessionLocal() as db:
            it_after = db.get(OpsPlanItem, p_item_id)
            self.assertEqual(it_after.close_source, "")
            self.assertIsNone(it_after.closed_by_report_id)

        # Case 13 + 15: 6 h + 12 h across two dates -> 2 dates, 0.75 days; overlapping drilling & completion flagged
        r_d1 = self._create_report(well_id=self.seed["well2_id"], scope="drilling", report_date="2026-04-10")
        self.assertEqual(self._save(r_d1, [_block(self.seed, "2026-04-10T00:00:00+01:00", "2026-04-10T06:00:00+01:00")]).status_code, 200)
        r_d2 = self._create_report(well_id=self.seed["well2_id"], scope="drilling", report_date="2026-04-11")
        self.assertEqual(self._save(r_d2, [_block(self.seed, "2026-04-11T00:00:00+01:00", "2026-04-11T12:00:00+01:00")]).status_code, 200)
        r_c1 = self._create_report(well_id=self.seed["well2_id"], scope="completion", report_date="2026-04-10", report_type="DCR")
        self.assertEqual(self._save(r_c1, [_block(self.seed, "2026-04-10T00:00:00+01:00", "2026-04-10T04:00:00+01:00")]).status_code, 200)
        with SessionLocal() as db:
            for rid in (r_d1["id"], r_d2["id"], r_c1["id"]):
                db.get(OpsDailyReport, rid).status = "approved"
            db.commit()
        ed_drl = self.client.get(f"{OPS}/elapsed-days", headers=self.h, params={"well_id": self.seed["well2_id"], "scope": "drilling"}).json()
        self.assertEqual(ed_drl["kpis"]["days_with_logs"], 2)
        self.assertEqual(ed_drl["kpis"]["total_minutes"], 1080)
        self.assertEqual(ed_drl["kpis"]["total_days"], 0.75)
        ed_both = self.client.get(f"{OPS}/elapsed-days", headers=self.h, params={"well_id": self.seed["well2_id"], "scope": ""}).json()
        self.assertEqual(sorted(ed_both["scopes_present"]), ["completion", "drilling"])
        self.assertEqual(len(ed_both["scope_sections"]), 2)

        # Case 16: two independent wells each 24 h -> 48 h (2.0 well-days) on portfolio dashboard
        w1_24 = self._create_report(well_id=self.seed["well_id"], scope="drilling", report_date="2026-04-20")
        self.assertEqual(self._save(w1_24, [_block(self.seed, "2026-04-20T00:00:00+01:00", "2026-04-21T00:00:00+01:00")]).status_code, 200)
        w2_24 = self._create_report(well_id=self.seed["well2_id"], scope="drilling", report_date="2026-04-20")
        self.assertEqual(self._save(w2_24, [_block(self.seed, "2026-04-20T00:00:00+01:00", "2026-04-21T00:00:00+01:00")]).status_code, 200)
        with SessionLocal() as db:
            db.get(OpsDailyReport, w1_24["id"]).status = "approved"
            db.get(OpsDailyReport, w2_24["id"]).status = "approved"
            db.commit()
        dash = self.client.get(f"{OPS}/dashboard", headers=self.h, params={"scope": "drilling", "from": "2026-04-20", "to": "2026-04-20"}).json()
        self.assertEqual(dash["kpis"]["total_logged_hours"], 48.0)

        # WO-TEST-01 & WO-TEST-02: bulk_assign skips cause on Planned, guide has well-path, sequence-export note
        ref = self.client.post(
            f"{OPS}/reports/bulk-assign",
            headers=self.h,
            json={"report_ids": [r_adj["id"]], "block_ids": [pj["blocks"][0]["id"]], "cause_code": "EQP"},
        ).json()
        self.assertEqual(ref["changed_count"], 0)
        self.assertTrue(ref["skipped"] and "Planned" in ref["skipped"][0]["reason"])
        exp = self.client.get(f"{OPS}/plans/{p_id}/sequence-export", headers=self.h).json()
        self.assertTrue(any("planned minus confirmed hours" in n for n in exp["notes"]))
        guide_ids = {t["id"] for t in self.client.get(f"{OPS}/guide", headers=self.h).json()}
        self.assertIn("well-path", guide_ids)


if __name__ == "__main__":
    unittest.main(verbosity=2)
