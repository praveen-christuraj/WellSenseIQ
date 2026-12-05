"""Timezone-safe time helpers.

SQLite returns naive ``DATETIME`` values and PostgreSQL returns aware ones. The
application stores UTC everywhere, so a naive value is assumed to be UTC and an
aware value is converted, never relabelled.
"""
from datetime import date, datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1), name="WAT")
WAT_TZ_NAME = "Africa/Lagos"
WAT_LABEL = "WAT (UTC+1:00)"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def as_wat(value: datetime | None) -> datetime | None:
    moment = as_utc(value)
    return moment.astimezone(WAT) if moment is not None else None


def wat_now() -> datetime:
    return utcnow().astimezone(WAT)


def wat_today() -> date:
    return wat_now().date()


def format_wat(value: datetime | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    moment = as_wat(value)
    return moment.strftime(fmt) if moment is not None else ""


def wat_day_bounds_utc(date_from: date | None, date_to: date | None) -> tuple[datetime | None, datetime | None]:
    """Return inclusive Lagos calendar-date bounds as a half-open UTC interval."""
    start = datetime.combine(date_from, datetime.min.time(), tzinfo=WAT).astimezone(timezone.utc) if date_from else None
    end = datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=WAT).astimezone(timezone.utc) if date_to else None
    return start, end


def is_expired(value: datetime | None, *, now: datetime | None = None) -> bool:
    moment = as_utc(value)
    return bool(moment is not None and moment <= (as_utc(now) or utcnow()))
