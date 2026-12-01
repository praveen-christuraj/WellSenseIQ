"""Casing & completion policy comparison routes (Phase D, plan §4).

Read: rig-well:read and one of afe:read / daily-cost:read (the Well-wise gate).
Export: rig-well:export, audited.
"""

from datetime import date

from fastapi import APIRouter, Query, Request, Response, Depends

from app.api.deps import Current, Db, granted, owner, require, require_any
from app.schemas.casing_policy_report import CasingPolicyComparisonExportAudit, CasingPolicyComparisonOut
from app.services import audit
from app.services.casing_policy_report import comparison

router = APIRouter(prefix="/reports/casing-policy-comparison", tags=["reports"])


@router.get(
    "",
    response_model=CasingPolicyComparisonOut,
    dependencies=[Depends(require("rig-well:read")), Depends(require_any("afe:read", "daily-cost:read"))],
)
def casing_policy_comparison(
    db: Db,
    user: Current,
    scope: str = Query(default="drilling", pattern="^(drilling|completion)$"),
    policy_id: str = Query(default="", max_length=36),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    include_draft: bool = Query(default=True),
) -> CasingPolicyComparisonOut:
    """Policy totals for one scope, with the well rows behind them (drill-through).

    Figures the caller cannot read come back as null (see the service docstring).
    """
    return comparison(
        db,
        user.organization_id,
        scope=scope,
        policy_id=policy_id,
        date_from=date_from,
        date_to=date_to,
        include_draft=include_draft,
        show_afe=owner(user) or "afe:read" in granted(user),
        show_daily=owner(user) or "daily-cost:read" in granted(user),
    )


@router.post(
    "/export-audit",
    status_code=204,
    dependencies=[Depends(require("rig-well:export"))],
)
def casing_policy_export_audit(
    data: CasingPolicyComparisonExportAudit, request: Request, db: Db, user: Current,
) -> Response:
    label = "Casing policies" if data.scope == "drilling" else "Completion policies"
    audit.record(
        db,
        organization_id=user.organization_id,
        actor=user,
        action="export",
        entity_type="casing_policy_report_export",
        entity_id=None,
        entity_label=label,
        summary=f"Exported {data.record_count} {label.lower()} comparison record(s) as {data.format.upper()}"
        + ("" if data.include_draft else "; submitted entries only"),
        request=request,
    )
    db.commit()
    return Response(status_code=204)
