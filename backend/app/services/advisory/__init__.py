"""Deterministic-first advisory generation for the guide.

The package turns facts the application has already computed into advisories a
reader can act on, optionally rephrases them with the local model, and keeps an
auditable record of both. It deliberately does not own any rule: findings come
from :mod:`app.domain.entry_rules` and :mod:`app.services.entry_checks`, and the
model is consulted only for wording.

Layering, from the bottom up:

``models``      typed candidate/evidence records (no database)
``evidence``    number extraction and the grounding check
``candidates``  findings -> candidates
``dedupe``      suppression of repeats
``formatter``   deterministic wording, optional model wording, grounding gate
``service``     persistence, listing, dismissal, notification materialisation
``page_guidance`` the curated per-page registry

Every function that can fail for environmental reasons returns a deterministic
result rather than raising: advice must never break the page it advises on.
"""

from app.services.advisory.models import Candidate, Evidence
from app.services.advisory.service import (
    dismiss_advice,
    explain_advice,
    get_advice,
    list_advice,
    record_candidates,
    refresh_entry,
    refresh_recent,
)

__all__ = [
    "Candidate",
    "Evidence",
    "dismiss_advice",
    "explain_advice",
    "get_advice",
    "list_advice",
    "record_candidates",
    "refresh_entry",
    "refresh_recent",
]
