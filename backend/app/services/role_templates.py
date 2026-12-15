"""Seeded access templates for the roles a well-costing organisation actually has.

The product ships *capabilities*, not *roles*: a role is tenant data an owner
names, renames and deletes. What was missing was a sane starting point, so an
administrator had to build "Costing Engineer" from 90 checkboxes and guess which
of them a costing engineer needs.

A template is therefore a **definition**, not a row:

* ``GET /role-templates`` shows each definition with the capabilities this
  workspace actually has, and names the ones it lacks (a deployment provisioned
  before a capability existed must not silently receive a partial role).
* ``POST /roles/{id}/apply-template`` replaces a role's capabilities with the
  template's set, intersected with what exists here, and audits the change.

Two invariants keep this safe:

1. The owner role can never be templated — it is immutable by provisioning.
2. A non-owner administrator can only apply a template whose every capability
   they hold themselves (enforced in ``app/api/rbac.py``), so applying a template
   cannot be used to escalate.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: Families group the checkbox grid in the interface and the template cards.
FAMILY_COSTING = "Costing"
FAMILY_OPERATIONS = "Operations"
FAMILY_SHARED = "Shared"


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    name: str
    summary: str
    capability_groups: tuple[tuple[str, tuple[str, ...]], ...] = field(default_factory=tuple)

    @property
    def capabilities(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for _, keys in self.capability_groups:
            for key in keys:
                seen[key] = None
        return tuple(seen)

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "summary": self.summary,
            "groups": [
                {"family": family, "capabilities": list(keys)}
                for family, keys in self.capability_groups
            ],
            "capabilities": list(self.capabilities),
        }


_READ_ONLY = ("read", "export")

_COSTING_ENTRY = (
    "rig-well:read", "rig-well:create", "rig-well:update", "rig-well:import", "rig-well:export",
    "afe:read", "afe:create", "afe:update", "afe:import", "afe:export", "afe:estimate", "afe:submit",
    "daily-cost:read", "daily-cost:create", "daily-cost:update", "daily-cost:import", "daily-cost:export",
    "daily-cost:submit", "daily-cost:reopen",
    "costing-sets:read", "costing-sets:create", "costing-sets:update", "costing-sets:import",
    "template:read", "template:create",
    # Backdated records: a costing engineer designs the datasets and loads the
    # legacy workbooks; deleting the library stays with an administrator.
    "custom-data:read", "custom-data:create", "custom-data:update",
    "custom-data:import", "custom-data:export",
    "mud-cost:opening-stock-update",
    "dashboard:costing",
)
_COSTING_SENIOR = _COSTING_ENTRY + (
    "afe:review",
    "invoice-processing:read", "invoice-processing:export",
    "cost-intelligence:read", "cost-intelligence:export",
    "daily-cost:amend",
    "daily-cost:reconcile", "daily-cost:reconcile-finalize",
)
_COSTING_RECONCILIATION = (
    "rig-well:read",
    "afe:read",
    "daily-cost:read", "daily-cost:export", "daily-cost:import",
    "daily-cost:reconcile", "daily-cost:reconcile-finalize",
    "daily-cost:restore",
    "invoice-processing:read",
    "custom-data:read",
    "dashboard:costing",
)
_COSTING_READ = tuple(f"{resource}:{action}" for resource in (
    "rig-well", "afe", "daily-cost", "costing-sets", "template", "cost-intelligence",
    "custom-reports", "custom-data",
) for action in _READ_ONLY if not (resource in {"cost-intelligence", "custom-reports"} and action == "export")) \
    + ("invoice-processing:read", "dashboard:costing", "assistant:read")

_OPS_ENTRY = (
    "ops-dashboard:read",
    "ops-report:read", "ops-report:create", "ops-report:update", "ops-report:import", "ops-report:export",
    "ops-report:print",
    "ops-master:read",
    "ops-plan:read",
    "ops-analytics:read",
    "ops-doc:read", "ops-doc:upload", "ops-doc:download",
    # The legacy rig/NPT logs are exactly what an operations role loads.
    "custom-data:read", "custom-data:import", "custom-data:export",
    "dashboard:operations",
    "assistant:read",
)
_OPS_SUPERVISOR = _OPS_ENTRY + (
    "ops-report:submit", "ops-report:approve", "ops-report:reopen", "ops-report:amend", "ops-report:review",
    "ops-report:milestone-edit",
    "ops-plan:update", "ops-plan:activate",
    "ops-master:create", "ops-master:update",
)
_OPS_READ = (
    "ops-dashboard:read", "ops-report:read", "ops-report:export", "ops-master:read",
    "ops-plan:read", "ops-analytics:read", "ops-analytics:export", "ops-doc:read", "ops-doc:download",
    "custom-data:read",
    "dashboard:operations", "assistant:read",
)

# Invoice digital sign-off templates. The stage capabilities are separate from
# milestone grants: only the preparer template normally receives milestone rights.
_INVOICE_PREPARER = (
    "invoice-processing:read", "invoice-processing:create", "invoice-processing:update",
    "invoice-processing:prepare", "invoice-processing:export",
    "invoice-processing:submit", "invoice-processing:verify", "invoice-processing:epicor",
    "invoice-processing:approve", "invoice-processing:payment",
    "invoice-processing:document-upload", "invoice-processing:document-download",
)
_INVOICE_CHECKER = (
    "invoice-processing:check",
)
_INVOICE_VERIFIER = (
    "invoice-processing:verify-approval",
)
_INVOICE_APPROVER = (
    "invoice-processing:approve-approval",
)

_TEAM_HEAD = (
    "rig-well:read",
    "afe:read", "afe:export", "afe:review", "afe:approve",
    "daily-cost:read", "daily-cost:export",
    "cost-intelligence:read",
    "invoice-processing:read",
    "ops-dashboard:read",
    "ops-report:read", "ops-report:approve", "ops-report:export",
    "ops-plan:read",
    "ops-analytics:read", "ops-analytics:export",
    "dashboard:combined",
    "assistant:read",
)

TEMPLATES: tuple[RoleTemplate, ...] = (
    RoleTemplate(
        key="costing-engineer",
        name="Costing Engineer",
        summary=(
            "Builds AFE estimates and posts the daily cost sheet for the wells they are assigned: "
            "read/create/update on Rig & Well, AFE and Daily Cost, with submit but no approval. "
            "Lands on the Costing dashboard; no operations page is opened by this role."
        ),
        capability_groups=((FAMILY_COSTING, _COSTING_ENTRY), (FAMILY_SHARED, ("assistant:read",))),
    ),
    RoleTemplate(
        key="senior-costing-engineer",
        name="Senior Costing Engineer",
        summary=(
            "Everything a Costing Engineer may do, plus AFE review, invoice read, Cost Intelligence "
            "and the audited daily-cost amendments used to correct a submitted sheet well after its date."
        ),
        capability_groups=(
            (FAMILY_COSTING, _COSTING_SENIOR),
            (FAMILY_SHARED, ("assistant:read",)),
        ),
    ),
    RoleTemplate(
        key="cost-reconciliation-engineer",
        name="Cost Reconciliation Engineer",
        summary=(
            "Reconciles Services & non-mud Consumables against proforma and actual vendor invoices "
            "without editing submitted daily cost sheets. Includes read-only IDVS access for linking invoices."
        ),
        capability_groups=(
            (FAMILY_COSTING, _COSTING_RECONCILIATION),
            (FAMILY_SHARED, ("assistant:read",)),
        ),
    ),
    RoleTemplate(
        key="cost-controller",
        name="Cost Controller (read-only)",
        summary=(
            "Reads every costing register and exports it. Cannot create, edit, submit or approve "
            "anything. Lands on the Costing dashboard."
        ),
        capability_groups=((FAMILY_COSTING, _COSTING_READ),),
    ),
    RoleTemplate(
        key="operations-engineer",
        name="Operations Engineer",
        summary=(
            "Writes the daily drilling/completion report for the tour: report read/create/update and "
            "import, with the code library, programme and analytics in read mode. Lands on the "
            "Operations dashboard; no AFE, daily-cost or invoice page is opened by this role."
        ),
        capability_groups=((FAMILY_OPERATIONS, _OPS_ENTRY), (FAMILY_SHARED, ("assistant:read",))),
    ),
    RoleTemplate(
        key="operations-supervisor",
        name="Operations Supervisor",
        summary=(
            "Everything an Operations Engineer may do, plus submit/approve/reopen/amend the daily "
            "report, activate a programme and edit the code library. This is the well-site "
            "sign-off role."
        ),
        capability_groups=((FAMILY_OPERATIONS, _OPS_SUPERVISOR), (FAMILY_SHARED, ("assistant:read",))),
    ),
    RoleTemplate(
        key="night-company-man",
        name="Night Company Man",
        summary=(
            "Reads and writes the daily report for the current tour, reads the code library, and "
            "cannot approve. Lands on the Operations dashboard."
        ),
        capability_groups=(
            (FAMILY_OPERATIONS, (
                "ops-report:read", "ops-report:create", "ops-report:update",
                "ops-master:read", "dashboard:operations",
            )),
            (FAMILY_SHARED, ("assistant:read",)),
        ),
    ),
    RoleTemplate(
        key="invoice-preparer",
        name="Invoice Preparer",
        summary=(
            "Creates and edits IDVS records, assigns the digital sign-off users and submits "
            "Prepared By. Normally owns the milestone tracking grants as well; it does not "
            "perform Checked By, Verified By or Approved By unless those are granted separately."
        ),
        capability_groups=((FAMILY_COSTING, _INVOICE_PREPARER),),
    ),
    RoleTemplate(
        key="invoice-checker",
        name="Invoice Checker",
        summary=(
            "Digital Checked By only. Opens IDVS records assigned to them, views supporting "
            "documents, then approves the check or returns it with remarks. Cannot create or "
            "edit IDVS records or run milestone actions."
        ),
        capability_groups=((FAMILY_COSTING, _INVOICE_CHECKER),),
    ),
    RoleTemplate(
        key="invoice-verifier",
        name="Invoice Verifier",
        summary=(
            "Digital Verified By only. Opens assigned IDVS records, views supporting documents, "
            "then verifies or returns with remarks. Does not grant IDVS create/edit or milestone rights."
        ),
        capability_groups=((FAMILY_COSTING, _INVOICE_VERIFIER),),
    ),
    RoleTemplate(
        key="invoice-approver",
        name="Invoice Approver",
        summary=(
            "Digital Approved By only. Opens assigned IDVS records, views supporting documents, "
            "then approves or returns with remarks. Does not grant IDVS create/edit or milestone rights."
        ),
        capability_groups=((FAMILY_COSTING, _INVOICE_APPROVER),),
    ),
    RoleTemplate(
        key="invoice-inbox-coordinator",
        name="Invoice Inbox Coordinator",
        summary=(
            "Registers incoming vendor invoices in Invoice Inbox, uploads supporting documents, "
            "screens completeness, creates IDVS drafts and tracks follow-ups. Cannot approve IDVS, "
            "override exact duplicates or verify payments."
        ),
        capability_groups=((
            FAMILY_COSTING,
            (
                "invoice-processing:read", "invoice-processing:inbox-register",
                "invoice-processing:inbox-screen", "invoice-processing:create",
                "invoice-processing:update", "invoice-processing:document-upload",
                "invoice-processing:document-download", "invoice-processing:exception-manage",
                "invoice-processing:followup-manage",
                "master-data:read", "rig-well:read",
            ),
        ),),
    ),
    RoleTemplate(
        key="invoice-accounts-tracker",
        name="Invoice Accounts & Epicor Tracker",
        summary=(
            "Tracks Accounts submissions/returns, records reported Epicor milestones, manages "
            "follow-ups and exceptions, and exports departmental reports. Cannot verify or reverse payments."
        ),
        capability_groups=((
            FAMILY_COSTING,
            (
                "invoice-processing:read", "invoice-processing:accounts-track",
                "invoice-processing:epicor-track", "invoice-processing:exception-manage",
                "invoice-processing:followup-manage", "invoice-processing:document-upload",
                "invoice-processing:document-download", "invoice-processing:export",
                "master-data:read", "rig-well:read",
            ),
        ),),
    ),
    RoleTemplate(
        key="invoice-payment-controller",
        name="Invoice Payment Controller",
        summary=(
            "Records departmental payment transactions, allocates payments across invoices, "
            "and manages vendor statements. Verification and reversal remain separate capabilities."
        ),
        capability_groups=((
            FAMILY_COSTING,
            (
                "invoice-processing:read", "invoice-processing:payment-record",
                "invoice-processing:adjustment-manage", "invoice-processing:followup-manage",
                "invoice-processing:document-upload", "invoice-processing:document-download",
                "invoice-processing:export", "master-data:read", "rig-well:read",
            ),
        ),),
    ),
    RoleTemplate(
        key="invoice-reconciliation-analyst",
        name="Invoice Reconciliation Analyst",
        summary=(
            "Uploads Epicor CSV/XLSX reports, configures column mappings, previews matches and "
            "reviews conflicts. Committing batches to canonical records requires reconcile-commit."
        ),
        capability_groups=((
            FAMILY_COSTING,
            (
                "invoice-processing:read", "invoice-processing:reconcile",
                "invoice-processing:epicor-track", "invoice-processing:export",
                "master-data:read", "rig-well:read",
            ),
        ),),
    ),
    RoleTemplate(
        key="team-head",
        name="Team Head / Manager",
        summary=(
            "Cross-module oversight: reads costing and operations, approves AFE and the daily report, "
            "exports both, and lands on the Portfolio dashboard. This is the role that needs the two "
            "modules in one place."
        ),
        capability_groups=(
            (FAMILY_COSTING, tuple(k for k in _TEAM_HEAD if not k.startswith("ops-") and k not in {"dashboard:combined", "assistant:read"})),
            (FAMILY_OPERATIONS, tuple(k for k in _TEAM_HEAD if k.startswith("ops-"))),
            (FAMILY_SHARED, ("dashboard:combined", "assistant:read")),
        ),
    ),
    RoleTemplate(
        key="operations-reader",
        name="Operations Reader",
        summary=(
            "Reads and exports the operations record — reports, programme, analytics and documents — "
            "without writing anything. For HSE, management and audit observers."
        ),
        capability_groups=((FAMILY_OPERATIONS, _OPS_READ),),
    ),
    RoleTemplate(
        key="viewer",
        name="Viewer (read-only)",
        summary=(
            "The widest read-only role: every costing and operations register, both dashboards and "
            "the Portfolio dashboard. Cannot change any record."
        ),
        capability_groups=(
            (FAMILY_COSTING, _COSTING_READ),
            (FAMILY_OPERATIONS, _OPS_READ),
            (FAMILY_SHARED, ("dashboard:combined", "assistant:read")),
        ),
    ),
)

BY_KEY: dict[str, RoleTemplate] = {template.key: template for template in TEMPLATES}


def template_for(key: str) -> RoleTemplate | None:
    return BY_KEY.get((key or "").strip().lower())


def resolve(template: RoleTemplate, available: set[str]) -> tuple[list[str], list[str]]:
    """Split a template's capabilities into (grantable here, not provisioned here)."""
    wanted = template.capabilities
    present = [key for key in wanted if key in available]
    missing = [key for key in wanted if key not in available]
    return present, missing
