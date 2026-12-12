"""Curated, machine-readable guidance for each page.

The guide already knows the application well; what it lacked was a surface that
says so *on* a page, before the reader has to ask. This registry supplies that
context deterministically: a title, one paragraph of orientation, the
capabilities the page uses, and the actions a reader may actually take.

Three rules keep it honest:

1. **Guidance is derived from permission, not asserted.** Every action carries
   the capability it needs; :func:`resolve` drops the actions the caller does
   not hold, so a page never advertises a button that would answer 403.
2. **Unknown pages degrade gracefully.** A route not in the registry returns a
   generic orientation marked ``known=False`` rather than an error — a missing
   entry is a documentation gap, not a broken page.
3. **The registry is data, not prose the model invents.** A model may later
   rephrase :attr:`PageGuidance.summary`, but the facts in it (what the page
   does, which actions exist) stay curated and reviewable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from app.api.deps import granted


@dataclass(frozen=True)
class GuidanceAction:
    """One action offered on a page, with the capability it requires."""

    label: str
    route: str
    permission: str = ""


@dataclass(frozen=True)
class PageGuidance:
    page: str
    known: bool
    title: str
    summary: str
    capabilities: tuple[str, ...]
    actions: tuple[GuidanceAction, ...] = ()


GENERIC_GUIDANCE = PageGuidance(
    page="",
    known=False,
    title="This page",
    summary=(
        "This screen is part of the same workspace as the rest of the application. "
        "Figures shown here follow the same rules as everywhere else: they are "
        "computed from the ledger, converted only across matching currencies, and "
        "visible only where your role holds the matching capability."
    ),
    capabilities=(),
    actions=(),
)

# Ordered most-specific first is not required: :func:`resolve` picks the longest
# matching prefix, so "/daily-cost/analysis" wins over "/daily-cost".
PAGE_GUIDANCE: dict[str, dict] = {
    "/daily-cost": {
        "title": "Daily cost sheets",
        "summary": (
            "One sheet per well per cost date. Lines are classified as services, "
            "consumables, tangibles or other expenses, and each service line carries "
            "the activity that decides whether it is planned, UPA or NPT. Entry "
            "checks compare a sheet with its own AFE history and the workspace's "
            "usual values; they advise, never block a save."
        ),
        "capabilities": ("daily-cost:read",),
        "actions": (
            GuidanceAction("New daily sheet", "/daily-cost", "daily-cost:create"),
            GuidanceAction("Well cost analysis", "/daily-cost/analysis", "daily-cost:read"),
            GuidanceAction("Entry checks", "/daily-cost", "daily-cost:read"),
        ),
    },
    "/daily-cost/analysis": {
        "title": "Well cost analysis",
        "summary": (
            "The whole-well costing page: the daily run sheet, AFE position, cost "
            "factors by group, classification, section, phase, activity, "
            "responsible party, forecast and out-of-scope spend. Every figure is a "
            "cut of the same ledger."
        ),
        "capabilities": ("daily-cost:read",),
        "actions": (
            GuidanceAction("Daily cost register", "/daily-cost", "daily-cost:read"),
            GuidanceAction("Forecast detail", "/daily-cost/analysis", "daily-cost:read"),
        ),
    },
    "/afe": {
        "title": "AFE register",
        "summary": (
            "Authorised budgets for a well. An estimate is built from service, "
            "consumable and tangible lines against the configured sections and "
            "phases, then submitted, reviewed and approved. Saving locks the rates "
            "the daily register reuses."
        ),
        "capabilities": ("afe:read",),
        "actions": (
            GuidanceAction("Build an estimate", "/afe", "afe:estimate"),
            GuidanceAction("Submit for review", "/afe", "afe:submit"),
            GuidanceAction("Approve", "/afe", "afe:approve"),
        ),
    },
    "/rig-well/wells": {
        "title": "Rig & Well Management",
        "summary": (
            "Rigs sit under blocks; wells sit under rigs with separate drilling and "
            "completion plans. A well moves Upcoming → Active → Final review → "
            "Completed, one step at a time. A Draft plan blocks new daily sheets "
            "and AFE estimates."
        ),
        "capabilities": ("rig-well:read",),
        "actions": (
            GuidanceAction("Well configuration", "/rig-well/wells", "rig-well:update"),
            GuidanceAction("Sub-activities", "/rig-well/sub-activities", "rig-well:create"),
        ),
    },
    "/operations/analytics": {
        "title": "Operations analytics",
        "summary": (
            "Progress curves by well and scope. Drilling plots time against measured "
            "depth; completion plots time against completion progress. Rate of "
            "penetration applies to drilling only and is reported as N/A on "
            "completion views."
        ),
        "capabilities": ("ops-analytics:read",),
        "actions": (
            GuidanceAction("Code library", "/operations/library", "ops-master:read"),
            GuidanceAction("Export chart", "/operations/analytics", "ops-analytics:export"),
        ),
    },
    "/operations/library": {
        "title": "Operations code library",
        "summary": (
            "Maintains operations, sub-phases, causes, responsible-agency labels and "
            "source marks, plus the correlations that map printed codes to "
            "criteria. Codes referenced by an active correlation cannot be deleted "
            "until they are unlinked."
        ),
        "capabilities": ("ops-master:read",),
        "actions": (
            GuidanceAction("Correlations", "/operations/library?tab=correlations", "ops-master:read"),
        ),
    },
    "/reports/cost-intelligence": {
        "title": "Cost Intelligence",
        "summary": (
            "A read-only statistical review of the cost record: daily spikes, "
            "cost drift, AFE and forecast overrun, NPT share, missing or stale "
            "sheets, and repeated or zero days."
        ),
        "capabilities": ("cost-intelligence:read",),
        "actions": (
            GuidanceAction("Well cost analysis", "/daily-cost/analysis", "daily-cost:read"),
        ),
    },
    "/master-data": {
        "title": "Master Data",
        "summary": (
            "The shared vocabulary of the workspace: currencies and exchange rates, "
            "units of measure, hole sections, phases, activities, vendors, services "
            "and priced catalogue items. Changes here propagate to future records; "
            "rates already used are snapshotted onto them."
        ),
        "capabilities": ("master-data:read",),
        "actions": (
            GuidanceAction("Services & consumables", "/master-data", "master-data:read"),
            GuidanceAction("Vendors & PO/SO", "/master-data/vendors", "master-data:read"),
        ),
    },
    "/security": {
        "title": "Security",
        "summary": (
            "Roles and capabilities decide what each person may read and change. "
            "Every action is checked against a capability; a figure you may not "
            "read is omitted rather than shown as a placeholder."
        ),
        "capabilities": ("security:read",),
        "actions": (
            GuidanceAction("Roles", "/security/roles", "roles:read"),
            GuidanceAction("Audit log", "/audit-logs", "audit:read"),
        ),
    },
}


def _normalise(page: str) -> str:
    value = (page or "").strip()
    if not value:
        return ""
    if not value.startswith("/"):
        value = f"/{value}"
    # Drop query and fragment: guidance is about the screen, not the filter state.
    for marker in ("?", "#"):
        value = value.split(marker, 1)[0]
    return value.rstrip("/") or "/"


def resolve(page: str, permissions: Iterable[str]) -> PageGuidance:
    """Return guidance for ``page``, limited to actions the caller may take.

    Matching is by longest route prefix, so ``/daily-cost/analysis`` resolves to
    its own entry rather than the parent. A caller holding ``*`` (an owner) may
    take every action.
    """
    wanted = _normalise(page)
    granted = set(permissions)
    owner = "*" in granted
    best_key = ""
    for key in PAGE_GUIDANCE:
        if wanted == key or wanted.startswith(key.rstrip("/") + "/"):
            if len(key) > len(best_key):
                best_key = key
    entry = PAGE_GUIDANCE.get(best_key) if best_key else None
    if entry is None:
        return GENERIC_GUIDANCE
    actions = tuple(
        action
        for action in entry.get("actions", ())
        if owner or not action.permission or action.permission in granted
    )
    return PageGuidance(
        page=wanted,
        known=True,
        title=entry["title"],
        summary=entry["summary"],
        capabilities=tuple(entry.get("capabilities", ())),
        actions=actions,
    )
