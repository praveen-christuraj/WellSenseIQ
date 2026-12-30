"""Read-only IDVS grant review. Run with python -m app.invoice_grant_inventory.

Keep the JSON lines in a restricted location. No grant is automatically revoked.
A stage grant alone does not establish assignment or actual use.
"""
import json
from collections import defaultdict

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import InvoiceApprovalAssignment, InvoiceSignoffMember, Permission, Role, User
from app.models.entities import role_permissions, user_roles

STAGES = {
    "invoice-processing:prepare": "prepared",
    "invoice-processing:check": "checked",
    "invoice-processing:verify-approval": "verified",
    "invoice-processing:approve-approval": "approved",
}
LEGACY = {"invoice-processing:create", "invoice-processing:update",
          "invoice-processing:verify", "invoice-processing:approve"}


def inventory(db):
    roles = {}
    for org, role, owner, key in db.execute(
        select(Role.organization_id, Role.id, Role.is_owner, Permission.key)
        .select_from(Role).outerjoin(role_permissions, role_permissions.c.role_id == Role.id)
        .outerjoin(Permission, (Permission.id == role_permissions.c.permission_id)
                   & (Permission.organization_id == Role.organization_id))
        .order_by(Role.organization_id, Role.id)
    ):
        grants, legacy = roles.setdefault((org, role), (set(STAGES.values()) if owner else set(), set()))
        if key in STAGES:
            grants.add(STAGES[key])
        if key in LEGACY:
            legacy.add(key)
    for (org, role), (grants, legacy) in roles.items():
        yield dict(kind="role", organization_id=org, role_id=role, stages=sorted(grants),
                   legacy=sorted(legacy), multiple_stages=len(grants) > 1)

    effective = defaultdict(set)
    for org, user, role in db.execute(
        select(User.organization_id, User.id, user_roles.c.role_id)
        .join(user_roles, user_roles.c.user_id == User.id)
    ):
        effective[org, user].update(roles.get((org, role), (set(),))[0])
    categories = defaultdict(set)
    member = InvoiceSignoffMember
    for org, user, stage in db.execute(
        select(member.organization_id, member.user_id, member.signoff_role)
        .where(member.is_active.is_(True), member.is_deleted.is_(False))
    ):
        categories[org, user].add(stage)
    for org, user in sorted(set(effective) | set(categories)):
        grants = effective[org, user]
        if grants or categories[org, user]:
            yield dict(kind="account", organization_id=org, user_id=user, stages=sorted(grants),
                       active_categories=sorted(categories[org, user]), multiple_stages=len(grants) > 1)
    assignment = InvoiceApprovalAssignment
    for org, invoice, user, stage, status in db.execute(
        select(assignment.organization_id, assignment.invoice_id, assignment.user_id,
               assignment.signoff_role, assignment.status)
        .order_by(assignment.organization_id, assignment.invoice_id, assignment.sort_order)
    ):
        yield dict(kind="assignment", organization_id=org, invoice_id=invoice, user_id=user,
                   stage=stage, status=status, currently_granted=stage in effective[org, user],
                   currently_eligible=stage in categories[org, user])


if __name__ == "__main__":
    with SessionLocal() as session:
        for record in inventory(session):
            print(json.dumps(record, sort_keys=True))
