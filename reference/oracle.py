"""The specification as code: the five decision functions of SPEC.md in
exact rational arithmetic.

Pure functions over sums. No floats, no I/O, no database, no network. This
is NOT the production engine; it is the independent reference the engine is
tested against, published so the rules can be read and run.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from fractions import Fraction

# --- Constants (SPEC.md §3) -------------------------------------------------

MIN_BASELINE_DAYS = 5
HOURLY_STALE_HOURS = 72
MIN_PROJECTION_DAYS = 3
SCAN_HOURS = 6
BASELINE_HOURS = 24
DOD_OFFSET_HOURS = 24
LIFT = Fraction(2)
SHARE = Fraction(1, 3)
K = 2
MIN_OVER_USD = Fraction(1, 2)   # the relative rules' dollar minimum (SPEC.md §3)

X_DETECT = frozenset({"Tax", "Credit", "Refund"})
X_ANCHOR = frozenset({"Tax"})
CE_FEE_SERVICE = "AWS Cost Explorer"   # the fee AWS charges per Cost Explorer call


@dataclass(frozen=True)
class Verdict:
    """What a rule returns: the decision and the numbers quoted in the alert.

    All amounts are unrounded Fractions; `round2` applies the product's
    cents-half-up policy."""
    breached: bool
    actual: Fraction
    over_usd: Fraction | None = None
    current_usd: Fraction | None = None
    baseline_usd: Fraction | None = None
    judged_hour: datetime | None = None
    judged_day: date | None = None
    window_hours: int | None = None


QUIET = Verdict(False, Fraction(0), over_usd=Fraction(0))


def round2(x: Fraction) -> Fraction:
    """Quantise to cents, half-up (ties away from zero), exactly."""
    scaled = abs(x) * 100 + Fraction(1, 2)
    cents = scaled.numerator // scaled.denominator
    return Fraction(-cents if x < 0 else cents, 100)


# --- Decision functions: sums -> verdict (SPEC.md §4) ------------------------

def daily_threshold(day_total: Fraction, threshold: Fraction) -> Verdict:
    """§4.1 — fire iff the latest complete day's NET total >= θ."""
    return Verdict(day_total >= threshold, day_total, over_usd=day_total - threshold)


def daily_anomaly(
    judged: Fraction,
    sum7: Fraction,
    covered_days: int,
    sum30: Fraction | None,
    threshold_pct: Fraction,
    recent_peak: Fraction = Fraction(0),
) -> Verdict:
    """§4.2 — judged day vs the mean of its covered week, gated by the
    recent peak.

    `sum30` may be None when the caller did not read it; the spec requires it
    only when the 7-day mean is not positive (the lazy fallback)."""
    if covered_days < MIN_BASELINE_DAYS:
        return QUIET
    baseline = sum7 / covered_days
    if baseline <= 0:
        if sum30 is None or sum30 / 30 <= 0:
            return QUIET
        baseline = sum30 / 30
    pct = (judged - baseline) / baseline * 100
    rising = (recent_peak <= 0
              or (judged - recent_peak) / recent_peak * 100 >= threshold_pct * SHARE)
    return Verdict(pct >= threshold_pct and rising and judged - baseline >= MIN_OVER_USD,
                   pct, over_usd=judged - baseline)


def percent_increase(current: Fraction, previous: Fraction,
                     threshold_pct: Fraction) -> Verdict:
    """§4.3 — current window vs the previous equal window; quiet when the
    previous window is not positive."""
    if previous <= 0:
        return QUIET
    pct = (current - previous) / previous * 100
    return Verdict(pct >= threshold_pct and current - previous >= MIN_OVER_USD,
                   pct, over_usd=current - previous)


def absolute_cap(mtd: Fraction, covered_days: int, today: date,
                 cap: Fraction) -> Verdict:
    """§4.4 — month-end projection vs cap; actual breach on low data."""
    if covered_days >= MIN_PROJECTION_DAYS:
        dim = calendar.monthrange(today.year, today.month)[1]
        projected = mtd / covered_days * dim
        return Verdict(projected >= cap, projected, over_usd=projected - cap)
    if mtd >= cap:
        return Verdict(True, mtd, over_usd=mtd - cap)
    return Verdict(False, Fraction(0))


def spike_bar(avg: Fraction, yesterday: Fraction) -> Fraction:
    """§4.5 — B = max(A, min(Y, LIFT·A)): yesterday clamped into [A, LIFT·A]."""
    return max(avg, min(yesterday, LIFT * avg))


HourInput = tuple[datetime, Fraction, Fraction, Fraction]
"""(hour_start, hour_total, baseline_sum_24h, same_hour_yesterday)"""


def hourly_spike(hours: list[HourInput], multiplier: Fraction,
                 first_hourly: datetime | None = None) -> Verdict:
    """§4.5 — scan the newest SCAN_HOURS hours, newest first; an hour counts
    only if it ran MIN_OVER_USD over its bar; the judged hour is the highest
    multiple, ties to the more recent (first seen)."""
    worst_m = Fraction(0)
    worst: tuple[datetime, Fraction, Fraction] | None = None
    for hour_start, hour_total, baseline_sum, yesterday in hours[:SCAN_HOURS]:
        if first_hourly is not None and \
                first_hourly > hour_start - timedelta(hours=BASELINE_HOURS):
            continue
        if baseline_sum <= 0:
            continue
        bar = spike_bar(baseline_sum / BASELINE_HOURS, yesterday)
        m = hour_total / bar
        if m >= multiplier and hour_total - bar >= MIN_OVER_USD and m > worst_m:
            worst_m, worst = m, (hour_start, hour_total, bar)
    if worst is None:
        return Verdict(False, worst_m)
    hour_start, hour_total, bar = worst
    return Verdict(True, worst_m, over_usd=hour_total - bar,
                   current_usd=hour_total, baseline_usd=bar,
                   judged_hour=hour_start)


# --- Aggregation: rows -> sums (SPEC.md §1, §2) -----------------------------

Row = tuple
"""(t, granularity, record_type, amount) or (t, granularity, record_type,
amount, service). A row without a service is not the Cost Explorer fee."""


def _fields(row: Row) -> tuple[datetime, str, str, Fraction, str | None]:
    t, g, r, a, *rest = row
    return t, g, r, a, (rest[0] if rest else None)


def _hourly_days(rows: list[Row]) -> set[date]:
    """Calendar days that hold at least one non-Tax hourly row."""
    return {_fields(x)[0].date() for x in rows
            if _fields(x)[1] == "hourly" and _fields(x)[2] not in X_ANCHOR}


def daily_edges(rows: list[Row]) -> set[date]:
    """W — the edge days of hourly history, day(F) and day(H), that also hold
    a non-Tax daily row. On these days the daily row is read."""
    f, h = earliest(rows, "hourly"), newest(rows, "hourly")
    if h is None:
        return set()
    daily = {t.date() for t, g, r, _a, _s in map(_fields, rows)
             if g == "daily" and r not in X_ANCHOR}
    return {f.date(), h.date()} & daily


def read_rows(rows: list[Row], leave_out_day: date | None = None) -> list[Row]:
    """The rows the daily-grain sums read (SPEC §1): one granularity per day.

    - Tax is never left out.
    - On a day in W, the non-Tax hourly rows are left out.
    - Elsewhere, a non-Tax daily row is left out when its day holds a
      non-Tax hourly row.
    - `leave_out_day` leaves out every hourly row of that day (SPEC §2)."""
    wins = daily_edges(rows)
    hourly = _hourly_days(rows)
    kept = []
    for row in rows:
        t, g, r, _a, _s = _fields(row)
        d = t.date()
        if g == "hourly" and d == leave_out_day:
            continue
        if r not in X_ANCHOR:
            if g == "hourly" and d in wins:
                continue
            if g == "daily" and d not in wins and d in hourly:
                continue
        kept.append(row)
    return kept


def _sum(rows: list[Row], start: datetime, end: datetime,
         granularity: str | None, exclude: frozenset[str], detect: bool) -> Fraction:
    return sum((a for t, g, r, a, s in map(_fields, rows)
                if start <= t < end
                and (granularity is None or g == granularity)
                and r not in exclude
                and not (detect and s == CE_FEE_SERVICE)),
               Fraction(0))


def net(rows: list[Row], start: datetime, end: datetime,
        leave_out_day: date | None = None) -> Fraction:
    """N over the half-open [start, end), on the rows `read_rows` keeps."""
    return _sum(read_rows(rows, leave_out_day), start, end, None, frozenset(), detect=False)


def hourly_net(rows: list[Row], start: datetime, end: datetime) -> Fraction:
    """N_hourly: every hourly row of every type, read as stored."""
    return _sum(rows, start, end, "hourly", frozenset(), detect=False)


def detection_net(rows: list[Row], start: datetime, end: datetime,
                  leave_out_day: date | None = None) -> Fraction:
    """N⁻: without X_detect and without the Cost Explorer fee."""
    return _sum(read_rows(rows, leave_out_day), start, end, None, X_DETECT, detect=True)


def detection_net_hourly(rows: list[Row], start: datetime, end: datetime) -> Fraction:
    """N⁻_hourly: every hourly row, read as stored. hourly_spike reads this,
    and the one-granularity-per-day rule does not apply to it."""
    return _sum(rows, start, end, "hourly", X_DETECT, detect=True)


def coverage(rows: list[Row], start: date, end: date, detect: bool = False,
             leave_out_day: date | None = None) -> int:
    """C — distinct calendar days in [start, end) with a row the rule's own
    sum counts: N (any type) by default, N⁻ with `detect`."""
    return len({t.date() for t, _g, r, _a, s in map(_fields, read_rows(rows, leave_out_day))
                if start <= t.date() < end
                and not (detect and (r in X_DETECT or s == CE_FEE_SERVICE))})


def newest(rows: list[Row], granularity: str) -> datetime | None:
    """H or D — newest non-Tax row at one granularity. Any service."""
    stamps = [t for t, g, r, _a, _s in map(_fields, rows)
              if g == granularity and r not in X_ANCHOR]
    return max(stamps) if stamps else None


def earliest(rows: list[Row], granularity: str) -> datetime | None:
    """F — where one granularity's history begins."""
    stamps = [t for t, g, r, _a, _s in map(_fields, rows)
              if g == granularity and r not in X_ANCHOR]
    return min(stamps) if stamps else None


def detection_earliest(rows: list[Row], granularity: str | None = None,
                       leave_out_day: date | None = None) -> datetime | None:
    """E (SPEC §4.3) — the oldest row N⁻ counts, after the read rule, kept
    to one granularity if given."""
    stamps = [t for t, g, r, _a, s in map(_fields, read_rows(rows, leave_out_day))
              if (granularity is None or g == granularity)
              and r not in X_DETECT and s != CE_FEE_SERVICE]
    return min(stamps) if stamps else None


def detection_anchor(rows: list[Row], now: datetime) -> tuple[str, datetime] | None:
    """α (SPEC §2): hourly data, unless it has gone stale while daily data
    moved on to a later day."""
    h = newest(rows, "hourly")
    d = newest(rows, "daily")
    if h is None:
        return ("daily", d) if d is not None else None
    if d is not None and d.date() > h.date() \
            and now - h > timedelta(hours=HOURLY_STALE_HOURS):
        return ("daily", d)
    return ("hourly", h)


def latest_complete_day(rows: list[Row], now: datetime) -> date | None:
    """d* — on the hourly anchor the newest hourly day is partial, so the
    day before it. On the daily anchor, the newest daily day, but never
    today: min(day(D), day(now) − 1)."""
    anchor = detection_anchor(rows, now)
    if anchor is None:
        return None
    kind, t = anchor
    if kind == "hourly":
        return t.date() - timedelta(days=1)
    return min(t.date(), now.date() - timedelta(days=1))


def partial_hourly_day(rows: list[Row], now: datetime) -> date | None:
    """On the daily anchor, the last hourly day leaves the daily rules'
    windows when it has no non-Tax daily row (SPEC §2)."""
    anchor = detection_anchor(rows, now)
    h = newest(rows, "hourly")
    if anchor is None or anchor[0] == "hourly" or h is None:
        return None
    return None if h.date() in daily_edges(rows) else h.date()


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())


# --- Composition: rows -> verdict -------------------------------------------

SAME_DAY_RULES = frozenset({"daily_threshold", "absolute_cap"})


def predict(rows: list[Row], rule_type: str, threshold: Fraction,
            window_hours: int, today: date, now: datetime | None = None,
            alerted: frozenset[date] = frozenset()) -> Verdict:
    """End to end: one account's rows, one rule, one verdict.

    `now` is the time of the check, and `today` is day(now). Without `now`,
    the check runs at midnight at the start of `today`.

    `rows` is the account's whole history, not a window: the read rule
    looks at the edges of hourly history and at every row of a day.

    `alerted` holds the judged days this rule has already alerted on for
    this account. Production sends one alert per rule, account and judged
    day, and does not judge such a day again (SPEC §4.6)."""
    day = timedelta(days=1)
    if now is None:
        now = _midnight(today)
    if now.date() != today:
        raise ValueError("today must be day(now)")

    if rule_type in ("daily_threshold", "daily_anomaly", "absolute_cap"):
        ref = latest_complete_day(rows, now)
        drop = partial_hourly_day(rows, now)
        verdict = QUIET
        if ref is not None and ref not in alerted:
            verdict = _judge_day(rows, rule_type, threshold, ref, today, drop)
            if verdict.breached:
                return verdict
        d = newest(rows, "daily")
        if rule_type in SAME_DAY_RULES and today not in alerted and d is not None \
                and d.date() == today and detection_anchor(rows, now)[0] == "daily":
            return _judge_today(rows, rule_type, threshold, today, drop)
        return verdict

    if rule_type == "percent_increase":
        found = detection_anchor(rows, now)
        if found is None:
            return QUIET
        kind, t = found
        if kind == "hourly":
            anchor, eff = t + timedelta(hours=1), window_hours
        else:
            anchor, eff = min(t + day, _midnight(today)), 24 * max(-(-window_hours // 24), 1)
        w = timedelta(hours=eff)
        h = newest(rows, "hourly")
        if kind == "daily" and h is not None and h.date() >= (anchor - 2 * w).date():
            return QUIET  # the windows still reach the last, partial hourly day
        e = detection_earliest(rows, "hourly" if kind == "hourly" else None,
                               h.date() if kind == "daily" and h is not None else None)
        if e is None or e > anchor - 2 * w:
            return QUIET  # the history does not reach the earlier window yet
        v = percent_increase(detection_net(rows, anchor - w, anchor),
                             detection_net(rows, anchor - 2 * w, anchor - w),
                             threshold)
        return v if v is QUIET else replace(v, window_hours=eff)

    if rule_type == "hourly_spike":
        found = detection_anchor(rows, now)
        if found is None or found[0] == "daily":
            return Verdict(False, Fraction(0))  # no hourly data, or it went stale
        h = found[1]
        hour = timedelta(hours=1)
        hours: list[HourInput] = []
        for k in range(SCAN_HOURS):
            start = h - k * hour
            y = start - timedelta(hours=DOD_OFFSET_HOURS)
            hours.append((
                start,
                detection_net_hourly(rows, start, start + hour),
                detection_net_hourly(rows, start - timedelta(hours=BASELINE_HOURS), start),
                detection_net_hourly(rows, y, y + hour),
            ))
        return hourly_spike(hours, threshold, earliest(rows, "hourly"))

    raise ValueError(f"unknown rule_type {rule_type!r}")


def _judge_day(rows: list[Row], rule_type: str, threshold: Fraction, ref: date,
               today: date, drop: date | None) -> Verdict:
    """The daily-grain rules on the latest complete day d*."""
    day = timedelta(days=1)
    s = _midnight(ref)

    if rule_type == "daily_threshold":
        v = daily_threshold(net(rows, s, s + day, drop), threshold)
        return replace(v, judged_day=ref)

    if rule_type == "daily_anomaly":
        covered = coverage(rows, ref - 7 * day, ref, detect=True, leave_out_day=drop)
        if covered < MIN_BASELINE_DAYS:
            return QUIET
        sum7 = detection_net(rows, s - 7 * day, s, drop)
        sum30 = detection_net(rows, s - 30 * day, s, drop) if sum7 <= 0 else None
        peak = max(detection_net(rows, s - k * day, s - (k - 1) * day, drop)
                   for k in range(1, K + 1))
        v = daily_anomaly(detection_net(rows, s, s + day, drop), sum7, covered,
                          sum30, threshold, peak)
        return replace(v, judged_day=ref) if v.breached else v

    month_start = today.replace(day=1)            # absolute_cap
    if ref < month_start:
        return Verdict(False, Fraction(0))
    v = absolute_cap(net(rows, _midnight(month_start), s + day, leave_out_day=drop),
                     coverage(rows, month_start, ref + day, leave_out_day=drop),
                     today, threshold)
    return replace(v, judged_day=ref) if v.breached else v


def _judge_today(rows: list[Row], rule_type: str, threshold: Fraction,
                 today: date, drop: date | None) -> Verdict:
    """The same-day check (SPEC §4.6): money already spent, no projection."""
    s = _midnight(today)
    start = s if rule_type == "daily_threshold" else _midnight(today.replace(day=1))
    spent = net(rows, start, s + timedelta(days=1), leave_out_day=drop)
    return Verdict(spent >= threshold, spent, over_usd=spent - threshold, judged_day=today)
