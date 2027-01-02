"""DST-safe cron occurrence computation.

``croniter`` interprets an expression against whatever anchor it is
given. When the anchor is a **timezone-aware** local datetime, croniter
3.x carries that anchor's fixed UTC offset forward across a DST
transition, so the civil firing time drifts: a ``03:30`` daily alert in
``Europe/Bucharest`` fires at ``04:30`` the day after the autumn
fall-back (B-08).

The correct pattern — documented by croniter itself — is to drive the
parser on **naive local wall time** and localize each result to the
target zone afterwards, so the configured civil time is preserved and
the UTC offset is recomputed for each occurrence's own date.

Both the firing runtime (``schedule_service``) and the editor preview
(``/v1/schedules/preview``) call through here, so a previewed time and
the time the schedule actually fires can never disagree.

Gap / fold policy (explicit):

  * **Ambiguous** fall-back wall times — a local time that occurs twice. A
    fixed hour (``30 3 * * *``) fires once, at the FIRST occurrence (the
    pre-transition offset, ``fold=0``). An every-hour expression
    (``*/5 * * * *``) means real time and fires in both passes of the hour.
  * **Nonexistent** spring-forward wall times — a local time skipped by
    the jump — resolve through the pre-transition offset, i.e. the
    equivalent real instant; the following day returns to the configured
    civil time.

Every occurrence is a real instant strictly after the previous one (and after
the anchor): two wall times can name one instant around a jump, and a wall
time already past can come back when the hour repeats.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from croniter import croniter

_JUMP_MARGIN = timedelta(hours=3)


def _every_hour(cron_expr: str) -> bool:
    """The expression's hour field is ``*``: it follows real time."""
    fields = cron_expr.split()
    return cron_expr.strip() == "@hourly" or (len(fields) >= 5 and fields[1] == "*")


def _iter_local(cron_expr: str, after_utc: datetime, tz: ZoneInfo) -> Iterator[datetime]:
    """Yield successive cron occurrences strictly after ``after_utc``,
    each as a tz-aware datetime in ``tz``, in increasing order.

    ``after_utc`` may be naive (assumed UTC) or aware. croniter runs on
    naive local wall time; each result is localized to ``tz`` with the
    gap/fold policy documented in the module docstring. Raises whatever
    croniter raises for an invalid expression, on the first ``next``.
    """
    last = after_utc.replace(tzinfo=UTC) if after_utc.tzinfo is None else after_utc.astimezone(UTC)
    every_hour = _every_hour(cron_expr)
    # Around a jump the wall clock is not enough to say what is still to come
    # (03:30 may return, or name 04:30): start a little earlier and keep what
    # is later than the anchor.
    near_jump = (last - _JUMP_MARGIN).astimezone(tz).utcoffset() != (last + _JUMP_MARGIN).astimezone(tz).utcoffset()
    start = last - _JUMP_MARGIN if near_jump else last
    it = croniter(cron_expr, start.astimezone(tz).replace(tzinfo=None))
    second_pass: list[datetime] = []   # the repeated hour's second occurrences
    while True:
        wall: datetime = it.get_next(datetime)
        # Attach the target zone (fold=0) so the offset is recomputed for
        # this occurrence's own date rather than inherited from the anchor.
        first = wall.replace(tzinfo=tz).astimezone(UTC)
        again = wall.replace(tzinfo=tz, fold=1).astimezone(UTC)
        if again > first and every_hour:
            second_pass.append(again)
        due = [first] if again > first else [*second_pass, first]
        if again <= first:
            second_pass = []
        for at in due:
            if at > last:
                last = at
                yield at.astimezone(tz)


def cron_next_utc(cron_expr: str, after_utc: datetime, tz: ZoneInfo) -> datetime:
    """Next cron occurrence strictly after ``after_utc``, as **naive UTC**.

    For storage in a naive-UTC ``DateTime`` column. See the module
    docstring for the DST gap/fold policy.
    """
    nxt = next(_iter_local(cron_expr, after_utc, tz))
    return nxt.astimezone(UTC).replace(tzinfo=None)


def cron_preview_local(
    cron_expr: str, after_utc: datetime, tz: ZoneInfo, count: int
) -> list[datetime]:
    """Next ``count`` occurrences strictly after ``after_utc``, each a
    tz-aware local datetime in ``tz``.

    For the schedule editor preview. Shares :func:`_iter_local` with the
    firing runtime so preview and firing agree across DST (B-08).
    """
    it = _iter_local(cron_expr, after_utc, tz)
    return [next(it) for _ in range(count)]
