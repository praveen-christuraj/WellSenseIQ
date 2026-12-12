"""Suppression of repeats.

``workflow.notify`` deliberately does not dedupe across calls: a security
broadcast and an approval request are different events. Advice is the opposite
case — the same finding surfacing on every save is exactly the noise a reader
dismisses the feature to escape. Dedupe therefore lives here, keyed on the
candidate's stable identity, and it distinguishes two very different states:

* **Already recorded and still open** — do not create a second row.
* **Dismissed** — do not recreate it while the underlying value is unchanged.
  A changed value produces a new fingerprint, which yields a new key, so the
  advisory returns on its own without the user having to "un-dismiss" it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.models.advice import AdviceRecord


def _now() -> datetime:
    return datetime.now(timezone.utc)


def existing_for_key(db, organization_id: str, dedupe_key: str) -> AdviceRecord | None:
    """The record already holding this exact finding, if any."""
    return db.scalar(select(AdviceRecord).where(
        AdviceRecord.organization_id == organization_id,
        AdviceRecord.dedupe_key == dedupe_key,
    ))


def suppressed(db, organization_id: str, candidate_key: str) -> bool:
    """True when a dismissed finding must stay dismissed for now.

    A dismissal suppresses regeneration for ``advisory_dismiss_suppress_hours``.
    Expiry is a safety valve: a genuinely persistent nuisance eventually
    reappears rather than being hidden forever by a single click.
    """
    row = db.scalar(select(AdviceRecord).where(
        AdviceRecord.organization_id == organization_id,
        AdviceRecord.dedupe_key == candidate_key,
        AdviceRecord.dismissed_at.is_not(None),
    ))
    if row is None or row.dismissed_at is None:
        return False
    moment = row.dismissed_at
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    window = timedelta(hours=max(0, int(get_settings().advisory_dismiss_suppress_hours)))
    return _now() - moment <= window


def user_dismissed(db, advice_id: str, user_id: str) -> bool:
    """True when this particular reader has already dismissed the record."""
    from app.models.advice import AdviceDismissal

    return db.scalar(select(AdviceDismissal.id).where(
        AdviceDismissal.advice_id == advice_id,
        AdviceDismissal.user_id == user_id,
    )) is not None
