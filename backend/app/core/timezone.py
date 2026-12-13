"""Asia/Kolkata (IST) timezone utilities for booking windows, unlock enforcement, and audit formatting."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

try:
    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    # Windows Python without tzdata package still guarantees exact +05:30 IST offset.
    IST_TZ = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")


def now_ist() -> datetime:
    """Return current timezone-aware datetime in Asia/Kolkata (IST)."""
    return datetime.now(IST_TZ)


def to_ist(dt: datetime) -> datetime:
    """Convert any aware or naive datetime cleanly into Asia/Kolkata (IST)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST_TZ)
    return dt.astimezone(IST_TZ)


def combine_ist(d: date, t: time) -> datetime:
    """Combine calendar date + time in Asia/Kolkata (IST)."""
    return datetime.combine(d, t, tzinfo=IST_TZ)


def parse_booking_datetime_ist(
    date_val: object, time_val: object, ts_val: object
) -> datetime | None:
    """Resolve an aware IST datetime from (date, time) or TIMESTAMPTZ fallback."""
    if ts_val:
        raw = str(ts_val).replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(raw)
            return to_ist(parsed)
        except ValueError:
            pass

    if date_val:
        d_str = str(date_val)[:10]
        t_str = str(time_val or "10:00")[:5]
        try:
            return combine_ist(date.fromisoformat(d_str), time.fromisoformat(t_str))
        except ValueError:
            return None
    return None


def format_ist_display(dt: datetime) -> str:
    """Format an aware datetime in human-readable IST."""
    return f"{to_ist(dt).strftime('%d %b %Y, %I:%M %p')} IST"
