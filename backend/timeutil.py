"""One timezone for the whole app.

Storage and the API are UTC: the database holds naive UTC datetimes, and the API
sends them with a "Z" suffix. Anything that means a *calendar day* — the date you
applied, "today" on the Goals tab, week boundaries — is computed in APP_TIMEZONE
(default America/New_York, i.e. Eastern: EST in winter, EDT in summer), so an
application sent at 9:55 PM Eastern counts for that day, not the next UTC day.
"""

from datetime import date, datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from backend import config


@lru_cache(maxsize=1)
def tz() -> ZoneInfo:
    return ZoneInfo(config.APP_TIMEZONE)  # needs the `tzdata` package on Windows


def utcnow() -> datetime:
    """Current time as naive UTC (how the database stores datetimes)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_utc(dt: datetime) -> datetime:
    """Treat a naive datetime as UTC; convert an aware one to UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def to_local(dt: datetime) -> datetime:
    return as_utc(dt).astimezone(tz())


def local_date(dt: datetime) -> date:
    """The calendar day (in APP_TIMEZONE) that a UTC datetime falls on."""
    return to_local(dt).date()


def today() -> date:
    return datetime.now(tz()).date()


def iso_utc(dt: datetime | None) -> str | None:
    """ISO 8601 with a Z suffix, for the API."""
    if dt is None:
        return None
    return as_utc(dt).isoformat().replace("+00:00", "Z")
