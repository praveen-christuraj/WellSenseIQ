"""Preserve actor identity for independent review and split adjustment decisions."""
from datetime import datetime, timezone
from itertools import product
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "b53a78f42e1d"
down_revision = "a0e9d447fa21"
branch_labels = depends_on = None

COLUMNS = {
    "ops_daily_reports": ("submitted_by_user_id", "approved_by_user_id"),
    "ops_report_revisions": ("submitted_by_user_id", "approved_by_user_id"),
    "invoice_adjustments": ("created_by_user_id",),
    "cost_reconciliations": ("created_by_user_id", "prepared_by_user_id", "finalized_by_user_id"),
    "cost_reconciliation_events": ("actor_user_id",),
}
DECIDE = "invoice-processing:adjustment-decide"


def _provision(db):
    for org in db.execute(sa.text("SELECT id FROM organizations")).scalars().all():
        pid = db.scalar(sa.text("SELECT id FROM permissions WHERE organization_id=:org AND key=:key"),
                        {"org": org, "key": DECIDE})
        if not pid:
            pid = str(uuid4())
            db.execute(sa.text("""
                INSERT INTO permissions (id, organization_id, key, description, created_at)
                VALUES (:pid, :org, :key, :description, :now)
            """), dict(pid=pid, org=org, key=DECIDE, description="Independently decide invoice adjustments",
                       now=datetime.now(timezone.utc)))
        db.execute(sa.text("""
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT r.id, CAST(:pid AS VARCHAR(36)) FROM roles r WHERE r.organization_id=:org AND r.is_owner
            AND NOT EXISTS (SELECT 1 FROM role_permissions rp
                            WHERE rp.role_id=r.id AND rp.permission_id=:pid)
        """), {"org": org, "pid": pid})


def _recover(db):
    # Only use tenant-local immutable events. Missing or conflicting evidence
    # leaves the identity unset. Never match to the current holder of a name.
    for table, (action, prefix) in product(
        ("ops_daily_reports", "ops_report_revisions"),
        (("submit", "submitted"), ("approve", "approved")),
    ):
        key = "id" if table == "ops_daily_reports" else "report_id"
        end = "" if key == "id" else "AND a.created_at <= r.captured_at"
        db.execute(sa.text(f"""
            UPDATE {table} AS target SET {prefix}_by_user_id=matched.actor
            FROM (
                SELECT r.id, MIN(a.actor_user_id) AS actor
                FROM {table} r JOIN audit_logs a
                  ON a.organization_id=r.organization_id AND a.entity_id=r.{key}
                WHERE a.entity_type='ops_report' AND a.action=:action
                  AND a.created_at>=r.{prefix}_at {end}
                  AND a.actor_email=r.{prefix}_by AND a.actor_email<>''
                GROUP BY r.id HAVING COUNT(*)=1
            ) AS matched WHERE target.id=matched.id AND target.{prefix}_by_user_id IS NULL
        """), {"action": action})

    db.execute(sa.text("""
        UPDATE invoice_adjustments AS i SET created_by_user_id=matched.actor
        FROM (
            SELECT organization_id, entity_id, MIN(actor_user_id) AS actor
            FROM audit_logs WHERE entity_type='invoice_adjustment' AND action='create'
            GROUP BY organization_id, entity_id HAVING COUNT(*)=1
        ) AS matched WHERE i.organization_id=matched.organization_id AND i.id=matched.entity_id
            AND i.created_by_user_id IS NULL
    """))
    db.execute(sa.text("""
        UPDATE cost_reconciliation_events AS target SET actor_user_id=matched.actor
        FROM (
            SELECT e.id, MIN(a.actor_user_id) AS actor
            FROM cost_reconciliation_events e JOIN audit_logs a
              ON a.organization_id=e.organization_id AND a.entity_id=e.reconciliation_id
            WHERE a.entity_type='cost_reconciliation' AND a.actor_email=e.actor_email AND a.actor_email<>''
              AND (a.action=e.action OR (a.action='create_and_finalize' AND e.action IN ('create','finalize'))
                   OR (a.action='update_and_finalize' AND e.action IN ('update','mode_switch','finalize')))
            GROUP BY e.id HAVING COUNT(DISTINCT a.actor_user_id)=1 AND COUNT(*)=COUNT(a.actor_user_id)
        ) AS matched WHERE target.id=matched.id AND target.actor_user_id IS NULL
    """))
    for field, actions in (
        ("created_by_user_id", "'create','import'"),
        ("prepared_by_user_id", "'create','import','update','mode_switch'"),
        ("finalized_by_user_id", "'finalize'"),
    ):
        predicate = " AND r.status='finalized'" if field == "finalized_by_user_id" else ""
        db.execute(sa.text(f"""
            UPDATE cost_reconciliations AS r SET {field}=(
                SELECT e.actor_user_id FROM cost_reconciliation_events e
                WHERE e.organization_id=r.organization_id AND e.reconciliation_id=r.id
                AND e.action IN ({actions}) ORDER BY e.revision DESC, e.acted_at DESC LIMIT 1
            ) WHERE r.{field} IS NULL{predicate}
        """))


def upgrade():
    for table, columns in COLUMNS.items():
        for column in columns:
            op.add_column(table, sa.Column(column, sa.String(36), nullable=True))
    _provision(op.get_bind())
    _recover(op.get_bind())


def downgrade():
    raise RuntimeError("Reverting independent approval would discard identity evidence. Keep the additive schema.")
