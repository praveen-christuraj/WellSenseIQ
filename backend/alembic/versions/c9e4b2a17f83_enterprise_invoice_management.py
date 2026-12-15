"""Enterprise invoice management: canonical inbox, lifecycle, payments, Epicor reconciliation, SLA & exceptions.

Additive migration extending ``invoice_idvs`` and ``invoice_attachments`` with
19 normalized, column-wise tables (zero JSON columns, every Numeric column is
``Numeric(28, 3)``), fine-grained RBAC capabilities, and an idempotent
historical backfill preserving existing IDVS records, approvals, attachments
and legacy paid provenance (never fabricating receipt dates or payment amounts).

Revision ID: c9e4b2a17f83
Revises: f1a7c3d95b29
Create Date: 2026-12-15 22:00:00.000000
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision = "c9e4b2a17f83"
down_revision = "f1a7c3d95b29"
branch_labels = None
depends_on = None

NUM = sa.Numeric(28, 3)
_NON_ALNUM = re.compile(r"[^A-Z0-9]+")

# New capabilities and conservative legacy-role inheritance (Owner always receives all).
NEW_CAPABILITIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("invoice-processing:inbox-register", "Register and edit incoming invoices in Invoice Inbox", ("invoice-processing:create", "invoice-processing:update")),
    ("invoice-processing:inbox-screen", "Screen inbox invoices, request missing documents and mark ready for IDVS", ("invoice-processing:verify", "invoice-processing:prepare")),
    ("invoice-processing:duplicate-override", "Authorize overriding an exact duplicate invoice warning", ()),
    ("invoice-processing:idvs-cancel", "Cancel a draft IDVS for recreation or authorize IDVS exemption", ("invoice-processing:configure",)),
    ("invoice-processing:accounts-track", "Record Accounts submission, acknowledgement and return events", ("invoice-processing:verify",)),
    ("invoice-processing:epicor-track", "Record manual Epicor registration, approval and status provenance", ("invoice-processing:epicor", "invoice-processing:approve")),
    ("invoice-processing:reconcile", "Upload, map, preview and review Epicor reconciliation exports", ("invoice-processing:epicor",)),
    ("invoice-processing:reconcile-commit", "Commit reviewed Epicor reconciliation batches to canonical records", ("invoice-processing:approve",)),
    ("invoice-processing:payment-record", "Record departmental payment transactions and allocations", ("invoice-processing:payment",)),
    ("invoice-processing:payment-verify", "Verify recorded payments and confirm settlement obligations", ("invoice-processing:approve",)),
    ("invoice-processing:payment-reverse", "Reverse verified payments or allocations and override overallocations", ()),
    ("invoice-processing:adjustment-manage", "Create, approve and reverse invoice credit notes and adjustments", ("invoice-processing:approve",)),
    ("invoice-processing:exception-manage", "Raise, investigate, hold, release and resolve invoice exceptions", ("invoice-processing:verify",)),
    ("invoice-processing:followup-manage", "Create and complete invoice follow-up tasks and run SLA checks", ("invoice-processing:create", "invoice-processing:verify")),
    ("invoice-processing:close", "Formally close settled canonical invoices", ("invoice-processing:approve",)),
]


def _lifecycle_cols() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(255), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(255), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _seed_capabilities(bind: sa.Connection) -> None:
    now = datetime.now(timezone.utc)
    orgs = sa.table("organizations", sa.column("id", sa.String))
    perms = sa.table(
        "permissions",
        sa.column("id", sa.String),
        sa.column("organization_id", sa.String),
        sa.column("key", sa.String),
        sa.column("description", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    roles = sa.table(
        "roles",
        sa.column("id", sa.String),
        sa.column("organization_id", sa.String),
        sa.column("is_owner", sa.Boolean),
    )
    role_perms = sa.table(
        "role_permissions",
        sa.column("role_id", sa.String),
        sa.column("permission_id", sa.String),
    )

    org_ids = [row[0] for row in bind.execute(sa.select(orgs.c.id)).fetchall()]
    for org_id in org_ids:
        existing_perms = {
            row[1]: row[0]
            for row in bind.execute(
                sa.select(perms.c.id, perms.c.key).where(perms.c.organization_id == org_id)
            ).fetchall()
        }
        for key, description, _ in NEW_CAPABILITIES:
            if key not in existing_perms:
                pid = str(uuid.uuid4())
                bind.execute(
                    sa.insert(perms).values(
                        id=pid,
                        organization_id=org_id,
                        key=key,
                        description=description,
                        created_at=now,
                    )
                )
                existing_perms[key] = pid

        org_roles = bind.execute(
            sa.select(roles.c.id, roles.c.is_owner).where(roles.c.organization_id == org_id)
        ).fetchall()
        for role_id, is_owner in org_roles:
            current_pid_rows = bind.execute(
                sa.select(role_perms.c.permission_id).where(role_perms.c.role_id == role_id)
            ).fetchall()
            current_pids = {r[0] for r in current_pid_rows}
            for key, _, inherit_from in NEW_CAPABILITIES:
                target_pid = existing_perms[key]
                if target_pid in current_pids:
                    continue
                if bool(is_owner) or any(existing_perms.get(src) in current_pids for src in inherit_from):
                    bind.execute(
                        sa.insert(role_perms).values(role_id=role_id, permission_id=target_pid)
                    )
                    current_pids.add(target_pid)


def _backfill_existing_idvs(bind: sa.Connection) -> None:
    """Idempotently create canonical invoice parents for every pre-existing invoice_idvs row.

    Preserves real recorded receipt dates and due dates from ``invoice_idvs``.
    NEVER fabricates payment transactions or payment amounts from ``paid_date``
    alone; legacy rows with ``paid_date`` are flagged ``legacy_paid_unreconciled``.
    """
    now = datetime.now(timezone.utc)
    idvs = sa.table(
        "invoice_idvs",
        sa.column("id", sa.String),
        sa.column("organization_id", sa.String),
        sa.column("canonical_invoice_id", sa.String),
        sa.column("idvs_number", sa.String),
        sa.column("invoice_number", sa.String),
        sa.column("invoice_date", sa.Date),
        sa.column("invoice_received_date", sa.Date),
        sa.column("vendor_id", sa.String),
        sa.column("vendor_code_snapshot", sa.String),
        sa.column("vendor_name_snapshot", sa.String),
        sa.column("order_id", sa.String),
        sa.column("order_number_snapshot", sa.String),
        sa.column("block_id", sa.String),
        sa.column("rig_id", sa.String),
        sa.column("well_id", sa.String),
        sa.column("location_id", sa.String),
        sa.column("description_category_id", sa.String),
        sa.column("description_category_snapshot", sa.String),
        sa.column("service_description", sa.String),
        sa.column("service_from", sa.Date),
        sa.column("service_to", sa.Date),
        sa.column("currency_code", sa.String),
        sa.column("invoice_total", NUM),
        sa.column("invoice_tax_total", NUM),
        sa.column("net_payable_amount", NUM),
        sa.column("payment_term_id", sa.String),
        sa.column("payment_tenure_days", sa.Integer),
        sa.column("due_date", sa.Date),
        sa.column("status", sa.String),
        sa.column("approval_status", sa.String),
        sa.column("sent_to_accounts_date", sa.Date),
        sa.column("epicor_received_date", sa.Date),
        sa.column("epicor_approved_date", sa.Date),
        sa.column("paid_date", sa.Date),
        sa.column("payment_reference", sa.String),
        sa.column("remarks", sa.String),
        sa.column("is_deleted", sa.Boolean),
        sa.column("deleted_at", sa.DateTime(timezone=True)),
        sa.column("created_by", sa.String),
        sa.column("updated_by", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    canon = sa.table(
        "invoice_records",
        sa.column("id", sa.String),
        sa.column("organization_id", sa.String),
        sa.column("tracking_number", sa.String),
        sa.column("invoice_number", sa.String),
        sa.column("normalized_invoice_number", sa.String),
        sa.column("invoice_date", sa.Date),
        sa.column("receipt_date", sa.Date),
        sa.column("receipt_method", sa.String),
        sa.column("vendor_id", sa.String),
        sa.column("vendor_code_snapshot", sa.String),
        sa.column("vendor_name_snapshot", sa.String),
        sa.column("order_id", sa.String),
        sa.column("order_number_snapshot", sa.String),
        sa.column("block_id", sa.String),
        sa.column("rig_id", sa.String),
        sa.column("well_id", sa.String),
        sa.column("location_id", sa.String),
        sa.column("description_category_id", sa.String),
        sa.column("service_category", sa.String),
        sa.column("service_description", sa.String),
        sa.column("service_from", sa.Date),
        sa.column("service_to", sa.Date),
        sa.column("currency_code", sa.String),
        sa.column("original_amount", NUM),
        sa.column("estimated_tax_amount", NUM),
        sa.column("payment_term_id", sa.String),
        sa.column("payment_tenure_days", sa.Integer),
        sa.column("due_date", sa.Date),
        sa.column("due_date_confirmed", sa.Boolean),
        sa.column("due_date_source", sa.String),
        sa.column("remarks", sa.String),
        sa.column("intake_status", sa.String),
        sa.column("idvs_status", sa.String),
        sa.column("accounts_status", sa.String),
        sa.column("epicor_status", sa.String),
        sa.column("payment_status", sa.String),
        sa.column("exception_status", sa.String),
        sa.column("reconciliation_status", sa.String),
        sa.column("accounts_first_submitted_date", sa.Date),
        sa.column("epicor_registered_date", sa.Date),
        sa.column("epicor_approved_date", sa.Date),
        sa.column("epicor_payment_ref", sa.String),
        sa.column("epicor_provenance", sa.String),
        sa.column("legacy_paid_date", sa.Date),
        sa.column("legacy_payment_reference", sa.String),
        sa.column("legacy_paid_unreconciled", sa.Boolean),
        sa.column("backfilled_from_idvs", sa.Boolean),
        sa.column("current_stage_cached", sa.String),
        sa.column("stage_entered_at", sa.DateTime(timezone=True)),
        sa.column("last_activity_at", sa.DateTime(timezone=True)),
        sa.column("is_deleted", sa.Boolean),
        sa.column("deleted_at", sa.DateTime(timezone=True)),
        sa.column("created_by", sa.String),
        sa.column("updated_by", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    events = sa.table(
        "invoice_lifecycle_events",
        sa.column("id", sa.String),
        sa.column("organization_id", sa.String),
        sa.column("canonical_invoice_id", sa.String),
        sa.column("idvs_id", sa.String),
        sa.column("category", sa.String),
        sa.column("event_type", sa.String),
        sa.column("summary", sa.String),
        sa.column("actor_name", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    attachments = sa.table(
        "invoice_attachments",
        sa.column("invoice_id", sa.String),
        sa.column("canonical_invoice_id", sa.String),
    )

    rows = bind.execute(
        sa.select(idvs).where(idvs.c.canonical_invoice_id.is_(None)).order_by(idvs.c.created_at)
    ).mappings().all()

    seen_vendor_norm: set[tuple[str, str, str]] = set()
    seq_by_org: dict[str, int] = {}

    for row in rows:
        org_id = row["organization_id"]
        seq_by_org[org_id] = seq_by_org.get(org_id, 0) + 1
        yr = row["invoice_received_date"].year if row["invoice_received_date"] else now.year
        short_id = row["id"].replace("-", "")[:6].upper()
        tracking = f"INV-{yr}-L{seq_by_org[org_id]:04d}-{short_id}"
        norm_num = _NON_ALNUM.sub("", (row["invoice_number"] or "").strip().upper())

        dup_status = "none"
        key = (org_id, row["vendor_id"] or "", norm_num)
        if not row["is_deleted"] and row["vendor_id"] and norm_num:
            if key in seen_vendor_norm:
                dup_status = "exact_override"
            else:
                seen_vendor_norm.add(key)

        appr = row["approval_status"] or "not_required"
        ms = row["status"] or "draft"
        if appr == "pending_check":
            idvs_st = "under_checking"
        elif appr == "pending_verification":
            idvs_st = "under_verification"
        elif appr == "pending_approval":
            idvs_st = "under_approval"
        elif appr == "returned":
            idvs_st = "returned"
        elif appr == "approved" or (appr == "not_required" and ms != "draft"):
            idvs_st = "approved"
        else:
            idvs_st = "draft"

        handed = appr in ("pending_check", "pending_verification", "pending_approval", "approved") or ms != "draft"
        intake_st = "handed_over" if handed else "ready_for_idvs"
        accounts_st = "submitted" if ms in ("sent_to_accounts", "epicor_pending", "approved") else "not_submitted"
        epicor_st = "approved" if ms == "approved" else ("registered" if ms == "epicor_pending" else "not_registered")
        epicor_prov = "reported" if epicor_st != "not_registered" else "none"
        legacy_paid = row["paid_date"] is not None
        payment_st = "unknown_unreconciled" if legacy_paid else "unpaid"

        if ms == "approved":
            stage = "awaiting_payment"
        elif ms == "epicor_pending":
            stage = "epicor_processing"
        elif ms == "sent_to_accounts":
            stage = "with_accounts"
        elif idvs_st == "approved" and handed:
            stage = "ready_for_accounts"
        elif idvs_st in ("under_checking", "under_verification", "under_approval"):
            stage = "idvs_approval"
        elif idvs_st == "returned":
            stage = "idvs_returned"
        else:
            stage = "idvs_draft"

        cid = str(uuid.uuid4())
        created_ts = row["created_at"] or now
        updated_ts = row["updated_at"] or created_ts
        bind.execute(
            sa.insert(canon).values(
                id=cid,
                organization_id=org_id,
                tracking_number=tracking,
                invoice_number=row["invoice_number"] or "",
                normalized_invoice_number=norm_num,
                invoice_date=row["invoice_date"],
                receipt_date=row["invoice_received_date"],
                receipt_method="direct_idvs",
                vendor_id=row["vendor_id"],
                vendor_code_snapshot=row["vendor_code_snapshot"] or "",
                vendor_name_snapshot=row["vendor_name_snapshot"] or "",
                order_id=row["order_id"],
                order_number_snapshot=row["order_number_snapshot"] or "",
                block_id=row["block_id"],
                rig_id=row["rig_id"],
                well_id=row["well_id"],
                location_id=row["location_id"],
                description_category_id=row["description_category_id"],
                service_category=row["description_category_snapshot"] or "",
                service_description=row["service_description"] or "",
                service_from=row["service_from"],
                service_to=row["service_to"],
                currency_code=row["currency_code"] or "",
                original_amount=row["invoice_total"],
                estimated_tax_amount=row["invoice_tax_total"],
                payment_term_id=row["payment_term_id"],
                payment_tenure_days=row["payment_tenure_days"],
                due_date=row["due_date"],
                due_date_confirmed=row["due_date"] is not None,
                due_date_source="idvs_backfill" if row["due_date"] is not None else "",
                remarks=row["remarks"] or "",
                intake_status=intake_st,
                idvs_status=idvs_st,
                accounts_status=accounts_st,
                epicor_status=epicor_st,
                payment_status=payment_st,
                exception_status="none",
                reconciliation_status="not_reconciled",
                accounts_first_submitted_date=row["sent_to_accounts_date"],
                epicor_registered_date=row["epicor_received_date"],
                epicor_approved_date=row["epicor_approved_date"],
                epicor_payment_ref=row["payment_reference"] or "",
                epicor_provenance=epicor_prov,
                legacy_paid_date=row["paid_date"],
                legacy_payment_reference=row["payment_reference"] or "",
                legacy_paid_unreconciled=legacy_paid,
                backfilled_from_idvs=True,
                current_stage_cached=stage,
                stage_entered_at=updated_ts,
                last_activity_at=updated_ts,
                is_deleted=bool(row["is_deleted"]),
                deleted_at=row["deleted_at"],
                created_by=row["created_by"] or "migration",
                updated_by=row["updated_by"] or "migration",
                created_at=created_ts,
                updated_at=updated_ts,
            )
        )
        if dup_status == "exact_override":
            bind.execute(
                sa.text(
                    "UPDATE invoice_records SET duplicate_status = 'exact_override', "
                    "duplicate_override_reason = 'Preserved legacy duplicate during migration backfill', "
                    "duplicate_override_by = 'migration' WHERE id = :cid"
                ),
                {"cid": cid},
            )
        bind.execute(
            sa.update(idvs).where(idvs.c.id == row["id"]).values(canonical_invoice_id=cid)
        )
        bind.execute(
            sa.update(attachments)
            .where(attachments.c.invoice_id == row["id"], attachments.c.canonical_invoice_id.is_(None))
            .values(canonical_invoice_id=cid)
        )
        bind.execute(
            sa.insert(events).values(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                canonical_invoice_id=cid,
                idvs_id=row["id"],
                category="system",
                event_type="backfilled_from_idvs",
                summary=f"Backfilled canonical invoice from existing IDVS {row['idvs_number']}"
                + (" (legacy paid date preserved without fabricating payment amount)" if legacy_paid else ""),
                actor_name="System Migration",
                created_at=now,
            )
        )


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"
    insp = sa.inspect(bind)

    # 1. Canonical invoice table
    op.create_table(
        "invoice_records",
        *_lifecycle_cols(),
        sa.Column("tracking_number", sa.String(60), nullable=False),
        sa.Column("invoice_number", sa.String(120), server_default="", nullable=False),
        sa.Column("normalized_invoice_number", sa.String(120), server_default="", nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=True),
        sa.Column("receipt_date", sa.Date(), nullable=True),
        sa.Column("receipt_time", sa.String(10), server_default="", nullable=False),
        sa.Column("receipt_method", sa.String(30), server_default="email", nullable=False),
        sa.Column("received_by", sa.String(160), server_default="", nullable=False),
        sa.Column("vendor_id", sa.String(36), sa.ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("vendor_code_snapshot", sa.String(50), server_default="", nullable=False),
        sa.Column("vendor_name_snapshot", sa.String(200), server_default="", nullable=False),
        sa.Column("order_id", sa.String(36), sa.ForeignKey("po_so_orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("order_number_snapshot", sa.String(100), server_default="", nullable=False),
        sa.Column("contract_reference", sa.String(120), server_default="", nullable=False),
        sa.Column("company_name", sa.String(200), server_default="", nullable=False),
        sa.Column("department", sa.String(150), server_default="", nullable=False),
        sa.Column("project", sa.String(150), server_default="", nullable=False),
        sa.Column("cost_centre", sa.String(100), server_default="", nullable=False),
        sa.Column("service_category", sa.String(150), server_default="", nullable=False),
        sa.Column("block_id", sa.String(36), sa.ForeignKey("blocks.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("rig_id", sa.String(36), sa.ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("afe_id", sa.String(36), sa.ForeignKey("afes.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("location_id", sa.String(36), sa.ForeignKey("invoice_locations.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("description_category_id", sa.String(36), sa.ForeignKey("invoice_description_categories.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("service_description", sa.String(500), server_default="", nullable=False),
        sa.Column("service_from", sa.Date(), nullable=True),
        sa.Column("service_to", sa.Date(), nullable=True),
        sa.Column("currency_code", sa.String(10), server_default="", nullable=False),
        sa.Column("original_amount", NUM, nullable=True),
        sa.Column("estimated_tax_amount", NUM, nullable=True),
        sa.Column("payment_term_id", sa.String(36), sa.ForeignKey("invoice_payment_terms.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("payment_tenure_days", sa.Integer(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("due_date_confirmed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("due_date_source", sa.String(40), server_default="", nullable=False),
        sa.Column("priority", sa.String(20), server_default="normal", nullable=False),
        sa.Column("assigned_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_user_name", sa.String(160), server_default="", nullable=False),
        sa.Column("assigned_team", sa.String(120), server_default="", nullable=False),
        sa.Column("coordinator_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("coordinator_name", sa.String(160), server_default="", nullable=False),
        sa.Column("source_reference", sa.String(200), server_default="", nullable=False),
        sa.Column("missing_doc_notes", sa.String(1000), server_default="", nullable=False),
        sa.Column("remarks", sa.String(2000), server_default="", nullable=False),
        sa.Column("intake_status", sa.String(30), server_default="received", nullable=False),
        sa.Column("idvs_status", sa.String(30), server_default="not_created", nullable=False),
        sa.Column("accounts_status", sa.String(30), server_default="not_submitted", nullable=False),
        sa.Column("epicor_status", sa.String(30), server_default="not_registered", nullable=False),
        sa.Column("payment_status", sa.String(30), server_default="unpaid", nullable=False),
        sa.Column("exception_status", sa.String(30), server_default="none", nullable=False),
        sa.Column("reconciliation_status", sa.String(30), server_default="not_reconciled", nullable=False),
        sa.Column("is_on_hold", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("hold_reason", sa.String(500), server_default="", nullable=False),
        sa.Column("hold_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hold_by", sa.String(160), server_default="", nullable=False),
        sa.Column("idvs_exempt", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("idvs_exempt_reason", sa.String(500), server_default="", nullable=False),
        sa.Column("idvs_exempt_by", sa.String(160), server_default="", nullable=False),
        sa.Column("idvs_exempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_closed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.String(160), server_default="", nullable=False),
        sa.Column("closure_remarks", sa.String(1000), server_default="", nullable=False),
        sa.Column("duplicate_status", sa.String(30), server_default="none", nullable=False),
        sa.Column("duplicate_of_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("duplicate_override_reason", sa.String(500), server_default="", nullable=False),
        sa.Column("duplicate_override_by", sa.String(160), server_default="", nullable=False),
        sa.Column("duplicate_override_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_stage_cached", sa.String(40), server_default="inbox_screening", nullable=False),
        sa.Column("stage_entered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sla_paused_seconds", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sla_pause_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accounts_first_submitted_date", sa.Date(), nullable=True),
        sa.Column("next_follow_up_date", sa.Date(), nullable=True),
        sa.Column("pending_action", sa.String(200), server_default="", nullable=False),
        sa.Column("escalation_state", sa.String(30), server_default="none", nullable=False),
        sa.Column("last_sla_reminder_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sla_reminder_stage", sa.String(40), server_default="", nullable=False),
        sa.Column("epicor_company", sa.String(80), server_default="", nullable=False),
        sa.Column("epicor_supplier_code", sa.String(80), server_default="", nullable=False),
        sa.Column("epicor_ap_ref", sa.String(120), server_default="", nullable=False),
        sa.Column("epicor_registered_date", sa.Date(), nullable=True),
        sa.Column("epicor_approved_date", sa.Date(), nullable=True),
        sa.Column("epicor_payment_scheduled_date", sa.Date(), nullable=True),
        sa.Column("epicor_payment_ref", sa.String(150), server_default="", nullable=False),
        sa.Column("epicor_provenance", sa.String(20), server_default="none", nullable=False),
        sa.Column("epicor_source", sa.String(200), server_default="", nullable=False),
        sa.Column("epicor_last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("epicor_last_verified_by", sa.String(160), server_default="", nullable=False),
        sa.Column("legacy_paid_date", sa.Date(), nullable=True),
        sa.Column("legacy_payment_reference", sa.String(150), server_default="", nullable=False),
        sa.Column("legacy_paid_unreconciled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("backfilled_from_idvs", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("idempotency_key", sa.String(120), server_default="", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="0", nullable=False),
        sa.UniqueConstraint("organization_id", "tracking_number", name="uq_invoice_records_org_tracking"),
        sa.CheckConstraint("intake_status IN ('received','screening_pending','missing_information','missing_documents','under_clarification','validated','ready_for_idvs','handed_over','rejected','cancelled')", name="ck_invoice_records_intake_status"),
        sa.CheckConstraint("idvs_status IN ('not_created','not_required','draft','under_checking','under_verification','under_approval','returned','approved','cancelled')", name="ck_invoice_records_idvs_status"),
        sa.CheckConstraint("accounts_status IN ('not_submitted','submitted','acknowledged','returned','processing_completed')", name="ck_invoice_records_accounts_status"),
        sa.CheckConstraint("epicor_status IN ('not_registered','registered','pending_approval','approved','rejected','cancelled')", name="ck_invoice_records_epicor_status"),
        sa.CheckConstraint("payment_status IN ('unknown_unreconciled','unpaid','partially_settled','fully_settled','overallocated_exception')", name="ck_invoice_records_payment_status"),
        sa.CheckConstraint("exception_status IN ('none','on_hold','disputed','under_investigation','resolved','cancelled')", name="ck_invoice_records_exception_status"),
        sa.CheckConstraint("reconciliation_status IN ('not_reconciled','matched','mismatch','requires_review','reconciled')", name="ck_invoice_records_recon_status"),
        sa.CheckConstraint("duplicate_status IN ('none','potential','exact_override','confirmed_duplicate')", name="ck_invoice_records_dup_status"),
        sa.CheckConstraint("priority IN ('low','normal','high','critical')", name="ck_invoice_records_priority"),
        sa.CheckConstraint("receipt_method IN ('email','portal','hard_copy','courier','hand_delivered','direct_idvs','import','other')", name="ck_invoice_records_receipt_method"),
        sa.CheckConstraint("epicor_provenance IN ('none','reported','verified_erp')", name="ck_invoice_records_epicor_prov"),
        sa.CheckConstraint("original_amount IS NULL OR original_amount >= 0", name="ck_invoice_records_orig_amt"),
        sa.CheckConstraint("estimated_tax_amount IS NULL OR estimated_tax_amount >= 0", name="ck_invoice_records_tax_amt"),
        sa.CheckConstraint("payment_tenure_days IS NULL OR payment_tenure_days >= 0", name="ck_invoice_records_tenure"),
        sa.CheckConstraint("sla_paused_seconds >= 0", name="ck_invoice_records_sla_paused"),
    )
    op.create_index("ix_invoice_records_organization_id", "invoice_records", ["organization_id"])
    op.create_index("ix_invoice_records_org_intake", "invoice_records", ["organization_id", "is_deleted", "intake_status"])
    op.create_index("ix_invoice_records_org_vendor", "invoice_records", ["organization_id", "vendor_id"])
    op.create_index("ix_invoice_records_org_norm_num", "invoice_records", ["organization_id", "normalized_invoice_number"])
    op.create_index("ix_invoice_records_org_receipt", "invoice_records", ["organization_id", "is_deleted", "receipt_date"])
    op.create_index("ix_invoice_records_org_due", "invoice_records", ["organization_id", "is_deleted", "due_date"])
    op.create_index("ix_invoice_records_org_assigned", "invoice_records", ["organization_id", "assigned_user_id"])
    op.create_index("ix_invoice_records_org_epicor_ref", "invoice_records", ["organization_id", "epicor_ap_ref"])
    op.create_index("ix_invoice_records_org_payment", "invoice_records", ["organization_id", "is_deleted", "payment_status"])
    op.create_index(
        "uq_invoice_records_org_vendor_norm_num",
        "invoice_records",
        ["organization_id", "vendor_id", "normalized_invoice_number"],
        unique=True,
        sqlite_where=sa.text(
            "vendor_id IS NOT NULL AND normalized_invoice_number <> '' AND is_deleted = 0 "
            "AND intake_status NOT IN ('rejected','cancelled') "
            "AND duplicate_status NOT IN ('exact_override','confirmed_duplicate')"
        ),
        postgresql_where=sa.text(
            "vendor_id IS NOT NULL AND normalized_invoice_number <> '' AND is_deleted = false "
            "AND intake_status NOT IN ('rejected','cancelled') "
            "AND duplicate_status NOT IN ('exact_override','confirmed_duplicate')"
        ),
    )
    op.create_index(
        "uq_invoice_records_org_idempotency",
        "invoice_records",
        ["organization_id", "idempotency_key"],
        unique=True,
        sqlite_where=sa.text("idempotency_key <> ''"),
        postgresql_where=sa.text("idempotency_key <> ''"),
    )

    # 2. Extend existing invoice_idvs (additive)
    idvs_uqs = {u["name"] for u in insp.get_unique_constraints("invoice_idvs") if u.get("name")}
    with op.batch_alter_table("invoice_idvs") as batch:
        batch.add_column(sa.Column("canonical_invoice_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("is_active_idvs", sa.Boolean(), server_default="true", nullable=False))
        batch.add_column(sa.Column("is_duplicate_override", sa.Boolean(), server_default="false", nullable=False))
        batch.add_column(sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("cancelled_by", sa.String(255), server_default="", nullable=False))
        batch.add_column(sa.Column("cancellation_reason", sa.String(500), server_default="", nullable=False))
        batch.create_foreign_key(
            "fk_invoice_idvs_canonical_invoice",
            "invoice_records",
            ["canonical_invoice_id"],
            ["id"],
            ondelete="SET NULL",
        )
        if "uq_invoice_idvs_org_vendor_invoice" in idvs_uqs:
            batch.drop_constraint("uq_invoice_idvs_org_vendor_invoice", type_="unique")
    op.create_index("ix_invoice_idvs_canonical_invoice_id", "invoice_idvs", ["canonical_invoice_id"])
    op.create_index(
        "uq_invoice_idvs_org_vendor_invoice",
        "invoice_idvs",
        ["organization_id", "vendor_id", "invoice_number"],
        unique=True,
        sqlite_where=sa.text("is_active_idvs = 1 AND is_deleted = 0 AND is_duplicate_override = 0"),
        postgresql_where=sa.text("is_active_idvs = true AND is_deleted = false AND is_duplicate_override = false"),
    )
    op.create_index(
        "uq_invoice_idvs_one_active_per_canonical",
        "invoice_idvs",
        ["organization_id", "canonical_invoice_id"],
        unique=True,
        sqlite_where=sa.text("canonical_invoice_id IS NOT NULL AND is_active_idvs = 1 AND is_deleted = 0"),
        postgresql_where=sa.text("canonical_invoice_id IS NOT NULL AND is_active_idvs = true AND is_deleted = false"),
    )

    # 3. Extend existing invoice_attachments (additive; reuse binary storage without duplicating bytes)
    att_fks = insp.get_foreign_keys("invoice_attachments")
    old_inv_fk = next(
        (fk["name"] for fk in att_fks if fk.get("constrained_columns") == ["invoice_id"] and fk.get("name")),
        None,
    )
    naming = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}
    with op.batch_alter_table("invoice_attachments", naming_convention=naming) as batch:
        batch.alter_column("invoice_id", existing_type=sa.String(36), nullable=True)
        if not is_sqlite and old_inv_fk:
            batch.drop_constraint(old_inv_fk, type_="foreignkey")
            batch.create_foreign_key(
                "fk_invoice_attachments_invoice_id_setnull",
                "invoice_idvs",
                ["invoice_id"],
                ["id"],
                ondelete="SET NULL",
            )
        batch.add_column(sa.Column("canonical_invoice_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("document_type", sa.String(40), server_default="other", nullable=False))
        batch.add_column(sa.Column("version_number", sa.Integer(), server_default="1", nullable=False))
        batch.add_column(sa.Column("supersedes_attachment_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("is_locked_evidence", sa.Boolean(), server_default="false", nullable=False))
        batch.create_foreign_key(
            "fk_invoice_attachments_canonical",
            "invoice_records",
            ["canonical_invoice_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_invoice_attachments_supersedes",
            "invoice_attachments",
            ["supersedes_attachment_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_check_constraint(
            "ck_invoice_attachments_parent",
            "invoice_id IS NOT NULL OR canonical_invoice_id IS NOT NULL",
        )
        batch.create_check_constraint("ck_invoice_attachments_version", "version_number >= 1")
    op.create_index("ix_invoice_attachments_canonical_deleted", "invoice_attachments", ["canonical_invoice_id", "is_deleted"])

    # 4. Operational allocations
    op.create_table(
        "invoice_operational_allocations",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("block_id", sa.String(36), sa.ForeignKey("blocks.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("rig_id", sa.String(36), sa.ForeignKey("rigs.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("well_id", sa.String(36), sa.ForeignKey("wells.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("afe_id", sa.String(36), sa.ForeignKey("afes.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("cost_centre", sa.String(100), server_default="", nullable=False),
        sa.Column("project", sa.String(150), server_default="", nullable=False),
        sa.Column("allocation_percent", NUM, nullable=False),
        sa.Column("allocated_amount", NUM, nullable=True),
        sa.Column("currency_code", sa.String(10), server_default="", nullable=False),
        sa.Column("notes", sa.String(500), server_default="", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("allocation_percent >= 0 AND allocation_percent <= 100", name="ck_inv_op_alloc_pct"),
        sa.CheckConstraint("allocated_amount IS NULL OR allocated_amount >= 0", name="ck_inv_op_alloc_amt"),
    )
    op.create_index("ix_inv_op_alloc_invoice", "invoice_operational_allocations", ["canonical_invoice_id", "sort_order"])
    op.create_index("ix_inv_op_alloc_scope", "invoice_operational_allocations", ["organization_id", "block_id", "rig_id", "well_id", "afe_id"])

    # 5. Document checklist
    op.create_table(
        "invoice_document_checklist",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_type", sa.String(40), nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("remarks", sa.String(500), server_default="", nullable=False),
        sa.Column("updated_by", sa.String(160), server_default="", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("canonical_invoice_id", "document_type", name="uq_inv_doc_checklist_type"),
        sa.CheckConstraint("status IN ('pending','received','missing','not_applicable','verified')", name="ck_inv_doc_checklist_status"),
    )
    op.create_index("ix_inv_doc_checklist_org_inv", "invoice_document_checklist", ["organization_id", "canonical_invoice_id"])

    # 6. Unified lifecycle events
    op.create_table(
        "invoice_lifecycle_events",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idvs_id", sa.String(36), sa.ForeignKey("invoice_idvs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("from_state", sa.String(60), server_default="", nullable=False),
        sa.Column("to_state", sa.String(60), server_default="", nullable=False),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("details", sa.String(2000), server_default="", nullable=False),
        sa.Column("reference_code", sa.String(150), server_default="", nullable=False),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_name", sa.String(160), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_inv_lifecycle_events_inv_time", "invoice_lifecycle_events", ["canonical_invoice_id", "created_at"])
    op.create_index("ix_inv_lifecycle_events_org_cat", "invoice_lifecycle_events", ["organization_id", "category", "created_at"])

    # 7. Accounts events
    op.create_table(
        "invoice_accounts_events",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("submitted_by", sa.String(160), server_default="", nullable=False),
        sa.Column("submitted_to", sa.String(160), server_default="", nullable=False),
        sa.Column("submission_reference", sa.String(150), server_default="", nullable=False),
        sa.Column("submission_method", sa.String(60), server_default="", nullable=False),
        sa.Column("return_reason", sa.String(1000), server_default="", nullable=False),
        sa.Column("current_responsibility", sa.String(160), server_default="", nullable=False),
        sa.Column("next_follow_up_date", sa.Date(), nullable=True),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("remarks", sa.String(1000), server_default="", nullable=False),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_name", sa.String(160), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("event_type IN ('submitted','acknowledged','returned','resubmitted','completed')", name="ck_inv_accounts_events_type"),
    )
    op.create_index("ix_inv_accounts_events_inv_date", "invoice_accounts_events", ["canonical_invoice_id", "event_date", "created_at"])

    # 8. Reconciliation mappings
    op.create_table(
        "invoice_reconciliation_mappings",
        *_lifecycle_cols(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500), server_default="", nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("epicor_company_default", sa.String(80), server_default="", nullable=False),
        sa.Column("col_ap_ref", sa.String(120), server_default="", nullable=False),
        sa.Column("col_invoice_number", sa.String(120), server_default="", nullable=False),
        sa.Column("col_vendor_code", sa.String(120), server_default="", nullable=False),
        sa.Column("col_vendor_name", sa.String(120), server_default="", nullable=False),
        sa.Column("col_invoice_date", sa.String(120), server_default="", nullable=False),
        sa.Column("col_currency", sa.String(120), server_default="", nullable=False),
        sa.Column("col_invoice_amount", sa.String(120), server_default="", nullable=False),
        sa.Column("col_status", sa.String(120), server_default="", nullable=False),
        sa.Column("col_registered_date", sa.String(120), server_default="", nullable=False),
        sa.Column("col_approved_date", sa.String(120), server_default="", nullable=False),
        sa.Column("col_payment_ref", sa.String(120), server_default="", nullable=False),
        sa.Column("col_payment_date", sa.String(120), server_default="", nullable=False),
        sa.Column("col_paid_amount", sa.String(120), server_default="", nullable=False),
        sa.Column("col_payment_currency", sa.String(120), server_default="", nullable=False),
        sa.Column("col_scheduled_date", sa.String(120), server_default="", nullable=False),
        sa.Column("col_company", sa.String(120), server_default="", nullable=False),
        sa.Column("col_remarks", sa.String(120), server_default="", nullable=False),
        sa.UniqueConstraint("organization_id", "name", name="uq_inv_recon_mapping_name"),
    )

    # 9. Reconciliation batches
    op.create_table(
        "invoice_reconciliation_batches",
        *_lifecycle_cols(),
        sa.Column("batch_number", sa.String(60), nullable=False),
        sa.Column("file_name", sa.String(300), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("file_format", sa.String(10), nullable=False),
        sa.Column("mapping_id", sa.String(36), sa.ForeignKey("invoice_reconciliation_mappings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mapping_name_snapshot", sa.String(120), server_default="", nullable=False),
        sa.Column("detected_headers", sa.String(4000), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="uploaded", nullable=False),
        sa.Column("total_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("valid_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("invalid_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("matched_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("unmatched_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ambiguous_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("conflict_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duplicate_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("committed_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("skipped_rows", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_duplicate_file", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("committed_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("committed_by_name", sa.String(160), server_default="", nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remarks", sa.String(1000), server_default="", nullable=False),
        sa.UniqueConstraint("organization_id", "batch_number", name="uq_inv_recon_batch_num"),
        sa.CheckConstraint("status IN ('uploaded','previewed','committed','failed','cancelled')", name="ck_inv_recon_batch_status"),
        sa.CheckConstraint("file_format IN ('csv','xlsx')", name="ck_inv_recon_batch_fmt"),
    )
    op.create_index("ix_inv_recon_batch_org_sha", "invoice_reconciliation_batches", ["organization_id", "file_sha256"])
    op.create_index("ix_inv_recon_batch_org_status", "invoice_reconciliation_batches", ["organization_id", "status", "created_at"])

    # 10. Epicor events
    op.create_table(
        "invoice_epicor_events",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reconciliation_batch_id", sa.String(36), sa.ForeignKey("invoice_reconciliation_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(30), nullable=False),
        sa.Column("provenance", sa.String(20), nullable=False),
        sa.Column("epicor_company", sa.String(80), server_default="", nullable=False),
        sa.Column("epicor_supplier_code", sa.String(80), server_default="", nullable=False),
        sa.Column("epicor_ap_ref", sa.String(120), server_default="", nullable=False),
        sa.Column("external_status", sa.String(60), server_default="", nullable=False),
        sa.Column("external_amount", NUM, nullable=True),
        sa.Column("external_currency", sa.String(10), server_default="", nullable=False),
        sa.Column("external_paid_amount", NUM, nullable=True),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("source_description", sa.String(200), server_default="", nullable=False),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("remarks", sa.String(1000), server_default="", nullable=False),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_name", sa.String(160), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("event_type IN ('manual_update','registered','approved','rejected','cancelled','payment_scheduled','reconciled')", name="ck_inv_epicor_events_type"),
        sa.CheckConstraint("provenance IN ('reported','verified_erp')", name="ck_inv_epicor_events_prov"),
    )
    op.create_index("ix_inv_epicor_events_inv_time", "invoice_epicor_events", ["canonical_invoice_id", "created_at"])

    # 11. Settlement obligations
    op.create_table(
        "invoice_settlement_obligations",
        *_lifecycle_cols(),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        sa.Column("obligation_amount", NUM, nullable=False),
        sa.Column("obligation_basis", sa.String(30), server_default="net_payable", nullable=False),
        sa.Column("source_idvs_id", sa.String(36), sa.ForeignKey("invoice_idvs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("confirmed_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confirmed_by_name", sa.String(160), server_default="", nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fx_rate_to_invoice", NUM, nullable=True),
        sa.Column("remarks", sa.String(500), server_default="", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("obligation_basis IN ('net_payable','adjusted_verified','payment_split','original_invoice','manual_confirmed')", name="ck_inv_oblig_basis"),
        sa.CheckConstraint("status IN ('draft','confirmed','superseded','cancelled')", name="ck_inv_oblig_status"),
        sa.CheckConstraint("obligation_amount >= 0", name="ck_inv_oblig_amount"),
    )
    op.create_index("ix_inv_oblig_org_inv", "invoice_settlement_obligations", ["organization_id", "canonical_invoice_id"])
    op.create_index(
        "uq_inv_oblig_active_per_ccy",
        "invoice_settlement_obligations",
        ["organization_id", "canonical_invoice_id", "currency_code"],
        unique=True,
        sqlite_where=sa.text("is_deleted = 0 AND status IN ('draft','confirmed')"),
        postgresql_where=sa.text("is_deleted = false AND status IN ('draft','confirmed')"),
    )

    # 12. Payments
    op.create_table(
        "invoice_payments",
        *_lifecycle_cols(),
        sa.Column("payment_number", sa.String(60), nullable=False),
        sa.Column("vendor_id", sa.String(36), sa.ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vendor_code_snapshot", sa.String(50), server_default="", nullable=False),
        sa.Column("vendor_name_snapshot", sa.String(200), server_default="", nullable=False),
        sa.Column("company_name", sa.String(200), server_default="", nullable=False),
        sa.Column("payment_reference", sa.String(150), server_default="", nullable=False),
        sa.Column("epicor_payment_reference", sa.String(150), server_default="", nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        sa.Column("gross_amount", NUM, nullable=False),
        sa.Column("exchange_rate_to_base", NUM, nullable=True),
        sa.Column("source", sa.String(30), server_default="manual", nullable=False),
        sa.Column("verification_status", sa.String(20), server_default="unverified", nullable=False),
        sa.Column("verified_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("verified_by_name", sa.String(160), server_default="", nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_reversed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.String(160), server_default="", nullable=False),
        sa.Column("reversal_reason", sa.String(500), server_default="", nullable=False),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reconciliation_batch_id", sa.String(36), sa.ForeignKey("invoice_reconciliation_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("external_fingerprint", sa.String(64), server_default="", nullable=False),
        sa.Column("remarks", sa.String(1000), server_default="", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="0", nullable=False),
        sa.UniqueConstraint("organization_id", "payment_number", name="uq_inv_payments_org_num"),
        sa.CheckConstraint("source IN ('manual','epicor_import','bank_advice','vendor_advice','legacy_migration')", name="ck_inv_payments_source"),
        sa.CheckConstraint("verification_status IN ('unverified','verified','rejected')", name="ck_inv_payments_verif"),
        sa.CheckConstraint("gross_amount > 0", name="ck_inv_payments_gross_pos"),
    )
    op.create_index("ix_inv_payments_org_vendor", "invoice_payments", ["organization_id", "vendor_id", "payment_date"])
    op.create_index("ix_inv_payments_org_date", "invoice_payments", ["organization_id", "is_deleted", "payment_date"])
    op.create_index(
        "uq_inv_payments_ext_fp",
        "invoice_payments",
        ["organization_id", "external_fingerprint"],
        unique=True,
        sqlite_where=sa.text("external_fingerprint <> '' AND is_deleted = 0 AND is_reversed = 0"),
        postgresql_where=sa.text("external_fingerprint <> '' AND is_deleted = false AND is_reversed = false"),
    )

    # 13. Payment allocations
    op.create_table(
        "invoice_payment_allocations",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("payment_id", sa.String(36), sa.ForeignKey("invoice_payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("obligation_id", sa.String(36), sa.ForeignKey("invoice_settlement_obligations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("currency_code", sa.String(10), nullable=False),
        sa.Column("allocated_amount", NUM, nullable=False),
        sa.Column("fx_rate_applied", NUM, nullable=True),
        sa.Column("obligation_equivalent_amount", NUM, nullable=True),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.String(160), server_default="", nullable=False),
        sa.Column("reversal_reason", sa.String(500), server_default="", nullable=False),
        sa.Column("is_overallocation_override", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("remarks", sa.String(500), server_default="", nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", sa.String(160), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("allocated_amount > 0", name="ck_inv_pay_alloc_pos"),
        sa.CheckConstraint("status IN ('active','reversed')", name="ck_inv_pay_alloc_status"),
    )
    op.create_index("ix_inv_pay_alloc_payment", "invoice_payment_allocations", ["payment_id", "status"])
    op.create_index("ix_inv_pay_alloc_invoice", "invoice_payment_allocations", ["canonical_invoice_id", "status"])

    # 14. Adjustments
    op.create_table(
        "invoice_adjustments",
        *_lifecycle_cols(),
        sa.Column("adjustment_number", sa.String(60), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("obligation_id", sa.String(36), sa.ForeignKey("invoice_settlement_obligations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("adjustment_type", sa.String(30), nullable=False),
        sa.Column("currency_code", sa.String(10), nullable=False),
        sa.Column("signed_amount", NUM, nullable=False),
        sa.Column("adjustment_date", sa.Date(), nullable=False),
        sa.Column("reference_number", sa.String(150), server_default="", nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("approved_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_name", sa.String(160), server_default="", nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by", sa.String(160), server_default="", nullable=False),
        sa.Column("reversal_reason", sa.String(500), server_default="", nullable=False),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(1000), server_default="", nullable=False),
        sa.UniqueConstraint("organization_id", "adjustment_number", name="uq_inv_adj_org_num"),
        sa.CheckConstraint("adjustment_type IN ('credit_note','debit_note','retention','retention_release','advance_recovery','withholding_adjustment','penalty','write_off','other')", name="ck_inv_adj_type"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','reversed')", name="ck_inv_adj_status"),
    )
    op.create_index("ix_inv_adj_org_inv", "invoice_adjustments", ["organization_id", "canonical_invoice_id", "status"])

    # 15. Reconciliation rows
    op.create_table(
        "invoice_reconciliation_rows",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("invoice_reconciliation_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("row_fingerprint", sa.String(64), server_default="", nullable=False),
        sa.Column("raw_ap_ref", sa.String(150), server_default="", nullable=False),
        sa.Column("raw_invoice_number", sa.String(150), server_default="", nullable=False),
        sa.Column("raw_vendor_code", sa.String(100), server_default="", nullable=False),
        sa.Column("raw_vendor_name", sa.String(200), server_default="", nullable=False),
        sa.Column("raw_invoice_date", sa.String(50), server_default="", nullable=False),
        sa.Column("raw_currency", sa.String(20), server_default="", nullable=False),
        sa.Column("raw_invoice_amount", sa.String(60), server_default="", nullable=False),
        sa.Column("raw_status", sa.String(80), server_default="", nullable=False),
        sa.Column("raw_registered_date", sa.String(50), server_default="", nullable=False),
        sa.Column("raw_approved_date", sa.String(50), server_default="", nullable=False),
        sa.Column("raw_payment_ref", sa.String(150), server_default="", nullable=False),
        sa.Column("raw_payment_date", sa.String(50), server_default="", nullable=False),
        sa.Column("raw_paid_amount", sa.String(60), server_default="", nullable=False),
        sa.Column("raw_payment_currency", sa.String(20), server_default="", nullable=False),
        sa.Column("raw_scheduled_date", sa.String(50), server_default="", nullable=False),
        sa.Column("raw_company", sa.String(80), server_default="", nullable=False),
        sa.Column("raw_remarks", sa.String(500), server_default="", nullable=False),
        sa.Column("norm_invoice_number", sa.String(120), server_default="", nullable=False),
        sa.Column("parsed_invoice_date", sa.Date(), nullable=True),
        sa.Column("parsed_currency", sa.String(10), server_default="", nullable=False),
        sa.Column("parsed_invoice_amount", NUM, nullable=True),
        sa.Column("parsed_registered_date", sa.Date(), nullable=True),
        sa.Column("parsed_approved_date", sa.Date(), nullable=True),
        sa.Column("parsed_payment_date", sa.Date(), nullable=True),
        sa.Column("parsed_paid_amount", NUM, nullable=True),
        sa.Column("parsed_scheduled_date", sa.Date(), nullable=True),
        sa.Column("normalized_status", sa.String(30), server_default="", nullable=False),
        sa.Column("validation_error", sa.String(500), server_default="", nullable=False),
        sa.Column("match_status", sa.String(30), server_default="valid_unmatched", nullable=False),
        sa.Column("matched_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("match_method", sa.String(60), server_default="", nullable=False),
        sa.Column("candidate_invoice_ids", sa.String(500), server_default="", nullable=False),
        sa.Column("conflict_codes", sa.String(300), server_default="", nullable=False),
        sa.Column("conflict_detail", sa.String(1000), server_default="", nullable=False),
        sa.Column("review_decision", sa.String(20), server_default="pending", nullable=False),
        sa.Column("reviewed_by", sa.String(160), server_default="", nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_action", sa.String(200), server_default="", nullable=False),
        sa.Column("applied_payment_id", sa.String(36), sa.ForeignKey("invoice_payments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("match_status IN ('valid_unmatched','matched','ambiguous','invalid','duplicate_in_batch','already_imported')", name="ck_inv_recon_row_match"),
        sa.CheckConstraint("review_decision IN ('pending','apply','skip','link_manual')", name="ck_inv_recon_row_decision"),
    )
    op.create_index("ix_inv_recon_row_batch", "invoice_reconciliation_rows", ["batch_id", "row_number"])
    op.create_index("ix_inv_recon_row_org_fp", "invoice_reconciliation_rows", ["organization_id", "row_fingerprint"])

    # 16. Exceptions
    op.create_table(
        "invoice_exceptions",
        *_lifecycle_cols(),
        sa.Column("exception_number", sa.String(60), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(20), server_default="medium", nullable=False),
        sa.Column("is_blocking", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("blocks_idvs_create", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("blocks_accounts_submit", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("blocks_payment", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("blocks_closure", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("pauses_sla", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("status", sa.String(30), server_default="open", nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.String(2000), server_default="", nullable=False),
        sa.Column("raised_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("raised_by_name", sa.String(160), server_default="", nullable=False),
        sa.Column("raised_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assigned_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_user_name", sa.String(160), server_default="", nullable=False),
        sa.Column("target_resolution_date", sa.Date(), nullable=True),
        sa.Column("resolution_remarks", sa.String(2000), server_default="", nullable=False),
        sa.Column("resolved_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_by_name", sa.String(160), server_default="", nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attachment_id", sa.String(36), sa.ForeignKey("invoice_attachments.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("organization_id", "exception_number", name="uq_inv_exc_org_num"),
        sa.CheckConstraint("severity IN ('low','medium','high','critical')", name="ck_inv_exc_severity"),
        sa.CheckConstraint("status IN ('open','under_investigation','resolved','cancelled')", name="ck_inv_exc_status"),
    )
    op.create_index("ix_inv_exc_org_inv_status", "invoice_exceptions", ["organization_id", "canonical_invoice_id", "status"])

    # 17. SLA rules
    op.create_table(
        "invoice_sla_rules",
        *_lifecycle_cols(),
        sa.Column("stage_key", sa.String(40), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("target_days", sa.Integer(), nullable=True),
        sa.Column("warning_days", sa.Integer(), nullable=True),
        sa.Column("escalation_days", sa.Integer(), nullable=True),
        sa.Column("day_basis", sa.String(20), server_default="working", nullable=False),
        sa.Column("pause_on_hold", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("reminder_cooldown_hours", sa.Integer(), server_default="24", nullable=False),
        sa.Column("escalate_to_permission", sa.String(100), server_default="", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("description", sa.String(500), server_default="", nullable=False),
        sa.UniqueConstraint("organization_id", "stage_key", name="uq_inv_sla_org_stage"),
        sa.CheckConstraint("day_basis IN ('calendar','working')", name="ck_inv_sla_basis"),
        sa.CheckConstraint("target_days IS NULL OR target_days >= 0", name="ck_inv_sla_target"),
        sa.CheckConstraint("warning_days IS NULL OR warning_days >= 0", name="ck_inv_sla_warning"),
        sa.CheckConstraint("escalation_days IS NULL OR escalation_days >= 0", name="ck_inv_sla_escalation"),
    )

    # 18. Holidays
    op.create_table(
        "invoice_holidays",
        *_lifecycle_cols(),
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.UniqueConstraint("organization_id", "holiday_date", name="uq_inv_holiday_org_date"),
    )

    # 19. Follow-ups
    op.create_table(
        "invoice_followups",
        *_lifecycle_cols(),
        sa.Column("followup_number", sa.String(60), nullable=False),
        sa.Column("canonical_invoice_id", sa.String(36), sa.ForeignKey("invoice_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("followup_type", sa.String(30), server_default="general", nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("notes", sa.String(2000), server_default="", nullable=False),
        sa.Column("priority", sa.String(20), server_default="normal", nullable=False),
        sa.Column("assigned_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_user_name", sa.String(160), server_default="", nullable=False),
        sa.Column("assigned_team", sa.String(120), server_default="", nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("completion_evidence", sa.String(1000), server_default="", nullable=False),
        sa.Column("completed_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dedupe_key", sa.String(200), server_default="", nullable=False),
        sa.Column("workflow_task_id", sa.String(36), sa.ForeignKey("workflow_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", "followup_number", name="uq_inv_followup_org_num"),
        sa.CheckConstraint("priority IN ('low','normal','high','critical')", name="ck_inv_followup_priority"),
        sa.CheckConstraint("status IN ('open','in_progress','completed','cancelled')", name="ck_inv_followup_status"),
    )
    op.create_index("ix_inv_followup_org_assigned", "invoice_followups", ["organization_id", "assigned_user_id", "status"])
    op.create_index("ix_inv_followup_org_inv", "invoice_followups", ["organization_id", "canonical_invoice_id", "status"])
    op.create_index("ix_inv_followup_dedupe", "invoice_followups", ["organization_id", "dedupe_key"])

    # 20. Workspace settings
    op.create_table(
        "invoice_workspace_settings",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("default_obligation_basis", sa.String(30), server_default="net_payable", nullable=False),
        sa.Column("due_soon_days", sa.Integer(), server_default="7", nullable=False),
        sa.Column("stale_update_days", sa.Integer(), server_default="14", nullable=False),
        sa.Column("require_screening_before_idvs", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("require_required_docs_before_idvs", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("dup_check_invoice_number", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("dup_check_amount_date", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("dup_check_po_amount", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("dup_check_file_hash", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("dup_date_window_days", sa.Integer(), server_default="3", nullable=False),
        sa.Column("reporting_currency", sa.String(10), server_default="", nullable=False),
        sa.Column("fx_policy_note", sa.String(500), server_default="", nullable=False),
        sa.Column("weekend_days", sa.String(20), server_default="sat,sun", nullable=False),
        sa.Column("updated_by", sa.String(255), server_default="", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", name="uq_inv_ws_settings_org"),
        sa.CheckConstraint("default_obligation_basis IN ('net_payable','adjusted_verified')", name="ck_inv_ws_oblig_basis"),
        sa.CheckConstraint("due_soon_days >= 0 AND due_soon_days <= 365", name="ck_inv_ws_due_soon"),
        sa.CheckConstraint("stale_update_days >= 1 AND stale_update_days <= 365", name="ck_inv_ws_stale"),
        sa.CheckConstraint("dup_date_window_days >= 0 AND dup_date_window_days <= 90", name="ck_inv_ws_dup_win"),
    )

    # 21. Saved views
    op.create_table(
        "invoice_saved_views",
        sa.Column("id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("is_shared", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("scope", sa.String(20), server_default="register", nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("filter_search", sa.String(200), server_default="", nullable=False),
        sa.Column("filter_lifecycle_stage", sa.String(40), server_default="", nullable=False),
        sa.Column("filter_intake_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_idvs_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_accounts_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_epicor_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_payment_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_exception_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_reconciliation_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_due_status", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_vendor_id", sa.String(36), server_default="", nullable=False),
        sa.Column("filter_currency", sa.String(10), server_default="", nullable=False),
        sa.Column("filter_block_id", sa.String(36), server_default="", nullable=False),
        sa.Column("filter_rig_id", sa.String(36), server_default="", nullable=False),
        sa.Column("filter_well_id", sa.String(36), server_default="", nullable=False),
        sa.Column("filter_assigned_user_id", sa.String(36), server_default="", nullable=False),
        sa.Column("filter_date_field", sa.String(30), server_default="", nullable=False),
        sa.Column("filter_date_from", sa.Date(), nullable=True),
        sa.Column("filter_date_to", sa.Date(), nullable=True),
        sa.Column("filter_on_hold", sa.Boolean(), nullable=True),
        sa.Column("filter_overdue", sa.Boolean(), nullable=True),
        sa.Column("sort_by", sa.String(40), server_default="receipt_date", nullable=False),
        sa.Column("sort_dir", sa.String(4), server_default="desc", nullable=False),
        sa.Column("hidden_columns", sa.String(1000), server_default="", nullable=False),
        sa.Column("pinned_columns", sa.String(500), server_default="", nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("scope IN ('register','inbox')", name="ck_inv_saved_view_scope"),
        sa.CheckConstraint("sort_dir IN ('asc','desc')", name="ck_inv_saved_view_sort_dir"),
    )
    op.create_index("ix_inv_saved_view_org_scope", "invoice_saved_views", ["organization_id", "scope", "user_id"])

    # Seed permissions and backfill historical IDVS rows
    _seed_capabilities(bind)
    _backfill_existing_idvs(bind)


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    # Remove newly added permissions
    keys = [k for k, _, _ in NEW_CAPABILITIES]
    perms = sa.table("permissions", sa.column("id", sa.String), sa.column("key", sa.String))
    role_perms = sa.table("role_permissions", sa.column("permission_id", sa.String))
    pids = [r[0] for r in bind.execute(sa.select(perms.c.id).where(perms.c.key.in_(keys))).fetchall()]
    if pids:
        bind.execute(sa.delete(role_perms).where(role_perms.c.permission_id.in_(pids)))
        bind.execute(sa.delete(perms).where(perms.c.id.in_(pids)))

    for tbl in (
        "invoice_saved_views",
        "invoice_workspace_settings",
        "invoice_followups",
        "invoice_holidays",
        "invoice_sla_rules",
        "invoice_exceptions",
        "invoice_reconciliation_rows",
        "invoice_adjustments",
        "invoice_payment_allocations",
        "invoice_payments",
        "invoice_settlement_obligations",
        "invoice_epicor_events",
        "invoice_reconciliation_batches",
        "invoice_reconciliation_mappings",
        "invoice_accounts_events",
        "invoice_lifecycle_events",
        "invoice_document_checklist",
        "invoice_operational_allocations",
    ):
        op.drop_table(tbl)

    # Remove attachments without an IDVS parent before restoring NOT NULL on invoice_id
    bind.execute(sa.text("DELETE FROM invoice_attachments WHERE invoice_id IS NULL"))
    op.drop_index("ix_invoice_attachments_canonical_deleted", table_name="invoice_attachments")
    with op.batch_alter_table("invoice_attachments") as batch:
        batch.drop_constraint("ck_invoice_attachments_parent", type_="check")
        batch.drop_constraint("ck_invoice_attachments_version", type_="check")
        batch.drop_constraint("fk_invoice_attachments_canonical", type_="foreignkey")
        batch.drop_constraint("fk_invoice_attachments_supersedes", type_="foreignkey")
        batch.drop_column("is_locked_evidence")
        batch.drop_column("supersedes_attachment_id")
        batch.drop_column("version_number")
        batch.drop_column("document_type")
        batch.drop_column("canonical_invoice_id")
        batch.alter_column("invoice_id", existing_type=sa.String(36), nullable=False)
        if not is_sqlite:
            batch.drop_constraint("fk_invoice_attachments_invoice_id_setnull", type_="foreignkey")
            batch.create_foreign_key(None, "invoice_idvs", ["invoice_id"], ["id"], ondelete="CASCADE")

    op.drop_index("uq_invoice_idvs_one_active_per_canonical", table_name="invoice_idvs")
    op.drop_index("uq_invoice_idvs_org_vendor_invoice", table_name="invoice_idvs")
    op.drop_index("ix_invoice_idvs_canonical_invoice_id", table_name="invoice_idvs")
    with op.batch_alter_table("invoice_idvs") as batch:
        batch.drop_constraint("fk_invoice_idvs_canonical_invoice", type_="foreignkey")
        batch.drop_column("cancellation_reason")
        batch.drop_column("cancelled_by")
        batch.drop_column("cancelled_at")
        batch.drop_column("is_duplicate_override")
        batch.drop_column("is_active_idvs")
        batch.drop_column("canonical_invoice_id")
        batch.create_unique_constraint(
            "uq_invoice_idvs_org_vendor_invoice",
            ["organization_id", "vendor_id", "invoice_number"],
        )

    op.drop_table("invoice_records")
