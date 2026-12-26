"""
JARVIS — Timezone Utilities
═══════════════════════════

Ensures all user-facing times are parsed and formatted in the user's local
timezone (auto-detected from Windows, defaulting to `Asia/Kolkata`), while
all database timestamps are stored consistently in UTC.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE_NAME = "Asia/Kolkata"
_IST_FALLBACK = timezone(timedelta(hours=5, minutes=30), name="IST")


def get_local_timezone() -> tzinfo:
    """
    Detect the local timezone, honoring `settings.user_timezone` if explicitly set.
    Defaults safely to Asia/Kolkata (+05:30) for this installation.
    """
    try:
        from config.settings import settings

        tz_name = getattr(settings, "user_timezone", "") or ""
        if tz_name.strip():
            return _resolve_tz_name(tz_name.strip())
    except Exception:
        pass

    # Try tzlocal if available
    try:
        import tzlocal  # type: ignore

        local_tz = tzlocal.get_localzone()
        name = str(local_tz)
        if "india" in name.lower() or "kolkata" in name.lower() or "calcutta" in name.lower():
            return _resolve_tz_name(DEFAULT_TIMEZONE_NAME)
        return local_tz
    except Exception:
        pass

    # Fallback to system astimezone() or IST
    try:
        sys_tz = datetime.now().astimezone().tzinfo
        if sys_tz is not None:
            return sys_tz
    except Exception:
        pass

    return _IST_FALLBACK


def _resolve_tz_name(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except Exception:
        # Windows may lack tzdata for certain keys; IST fixed offset works reliably
        if name.lower() in ("asia/kolkata", "asia/calcutta", "ist", "india standard time"):
            return _IST_FALLBACK
        return datetime.now().astimezone().tzinfo or timezone.utc


def now_local(tz: tzinfo | None = None) -> datetime:
    """Return current timezone-aware datetime in the local timezone."""
    return datetime.now(tz or get_local_timezone())


def now_utc() -> datetime:
    """Return current timezone-aware datetime in UTC."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime, assume_local: bool = False) -> datetime:
    """
    Convert any datetime to timezone-aware UTC.
    - If naive and `assume_local=False` (e.g., read from SQLite UTC column), attaches UTC.
    - If naive and `assume_local=True` (e.g., parsed user input), interprets as local TZ first.
    """
    if dt.tzinfo is None:
        if assume_local:
            dt = dt.replace(tzinfo=get_local_timezone())
        else:
            return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_local(dt: datetime, tz: tzinfo | None = None) -> datetime:
    """Convert a UTC (or naive-UTC SQLite) datetime into local time for display/speech."""
    target = tz or get_local_timezone()
    return ensure_utc(dt, assume_local=False).astimezone(target)


def format_local(dt: datetime, fmt: str = "%I:%M %p on %B %d, %Y", tz: tzinfo | None = None) -> str:
    """Format a stored UTC datetime in local time with timezone abbreviation."""
    local_dt = to_local(dt, tz=tz)
    label = local_dt.tzname() or ""
    if "India Standard Time" in label:
        label = "IST"
    text = local_dt.strftime(fmt)
    return f"{text} {label}".strip()


def local_day_bounds_utc(reference_utc: datetime | None = None, tz: tzinfo | None = None) -> tuple[datetime, datetime]:
    """Return (start_of_local_day_utc, end_of_local_day_utc) for accurate 'today' queries."""
    local_tz = tz or get_local_timezone()
    ref_local = (reference_utc or now_utc()).astimezone(local_tz)
    start_local = ref_local.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
