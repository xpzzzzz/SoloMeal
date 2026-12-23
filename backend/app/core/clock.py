"""The kitchen's clock: a day begins at midnight in China, wherever the server runs.

Containers run in UTC, where ``date.today()`` is still yesterday until 08:00 in Beijing. Every rule
about a calendar day (expiry, price dates, meal dates, the home page) takes its day from here.
"""

from datetime import date, datetime, time, timedelta, timezone

# Asia/Shanghai has no DST, so a fixed offset also works on hosts without the optional IANA
# tzdata package, such as Windows.
SHANGHAI = timezone(timedelta(hours=8))


def utc_now() -> datetime:
    """The one place that reads the system clock for a day; tests stand at another moment here."""
    return datetime.now(timezone.utc)


def shanghai_now() -> datetime:
    return utc_now().astimezone(SHANGHAI)


def shanghai_today() -> date:
    return shanghai_now().date()


def shanghai_day(value: datetime) -> date:
    """The day a moment falls on. The database keeps UTC without a zone."""
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(SHANGHAI).date()


def day_start(day: date) -> datetime:
    """When that day begins, as the database keeps moments: UTC without a zone."""
    return datetime.combine(day, time.min, SHANGHAI).astimezone(timezone.utc).replace(tzinfo=None)
