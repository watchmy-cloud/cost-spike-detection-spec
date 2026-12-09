"""Every branch of the oracle, and the known limits SPEC.md states.

test_proofs.py checks the theorems. This file checks the rest: each quiet
path, each fallback, and the gaps the spec writes down instead of hiding.
"""
from datetime import date, datetime, timedelta
from fractions import Fraction as F

import pytest

from reference import oracle as o

H = timedelta(hours=1)
D = timedelta(days=1)
T0 = datetime(2026, 3, 2)  # a Monday
TODAY = date(2026, 4, 1)
NOW = datetime(2026, 4, 1)
CE = o.CE_FEE_SERVICE


def hourly_days(levels, start=T0):
    """Daily totals as 24 equal hourly rows each, plus one row of a partial
    day, so the last listed day is the latest COMPLETE one."""
    rows = []
    for i, lvl in enumerate(levels):
        rows += [(start + i * D + k * H, "hourly", "Usage", lvl / 24) for k in range(24)]
    rows.append((start + len(levels) * D, "hourly", "Usage", F(1)))
    return rows


def daily_days(levels, start=T0):
    return [(start + i * D, "daily", "Usage", lvl) for i, lvl in enumerate(levels)]


# --- d*: the latest complete day (SPEC §2) ----------------------------------

def test_d_star_is_the_newest_daily_row_without_hourly_data():
    assert o.latest_complete_day(daily_days([F(1)] * 3), NOW) == (T0 + 2 * D).date()


def test_d_star_is_none_without_data():
    assert o.latest_complete_day([], NOW) is None


def test_d_star_ignores_tax_rows():
    rows = [(T0, "daily", "Tax", F(5))]
    assert o.latest_complete_day(rows, NOW) is None


# --- daily_threshold through predict (SPEC §4.1) -----------------------------

def test_daily_threshold_reads_the_net_day_with_every_record_type():
    rows = daily_days([F(100)] * 3) + [(T0 + 2 * D, "daily", "Tax", F(20))]
    v = o.predict(rows, "daily_threshold", F(120), 24, TODAY)
    assert (v.breached, v.actual, v.over_usd) == (True, F(120), F(0))


def test_daily_threshold_is_quiet_without_data():
    assert not o.predict([], "daily_threshold", F(1), 24, TODAY).breached


# --- daily_anomaly: quiet paths and the 30-day fallback (SPEC §4.2) ----------

def test_daily_anomaly_is_quiet_without_data():
    assert o.predict([], "daily_anomaly", F(30), 24, TODAY) == o.QUIET


def test_daily_anomaly_is_quiet_below_five_covered_days():
    v = o.predict(hourly_days([F(100)] * 4 + [F(1000)]), "daily_anomaly", F(30), 24, TODAY)
    assert v == o.QUIET


def test_30_day_fallback_divides_by_30_not_by_covered_days():
    # 10 days at $100, then 7 days at $0 (rows present), then a $100 day.
    rows = hourly_days([F(100)] * 10 + [F(0)] * 7 + [F(100)])
    v = o.predict(rows, "daily_anomaly", F(30), 24, TODAY)
    # 30-day window holds the 10 paid days: 1000 / 30, not 1000 / 10.
    baseline = F(1000, 30)
    assert v.breached
    assert v.actual == (100 - baseline) / baseline * 100 == 200


def test_30_day_fallback_is_not_read_under_a_healthy_week():
    assert o.daily_anomaly(F(130), F(700), 7, None, F(30)).breached


# --- percent_increase through predict (SPEC §4.3) ----------------------------

def test_percent_increase_on_hourly_data_uses_the_window_as_given():
    rows = [(T0 + k * H, "hourly", "Usage", F(1)) for k in range(4)]
    rows += [(T0 + (4 + k) * H, "hourly", "Usage", F(2)) for k in range(4)]
    v = o.predict(rows, "percent_increase", F(100), 4, TODAY)
    assert (v.breached, v.actual, v.over_usd) == (True, F(100), F(4))


def test_percent_increase_is_quiet_without_data():
    assert o.predict([], "percent_increase", F(10), 6, TODAY) == o.QUIET


# --- absolute_cap through predict (SPEC §4.4) --------------------------------

def test_absolute_cap_projects_the_month_from_covered_days():
    start = datetime(2026, 4, 1)
    rows = daily_days([F(50)] * 10, start)
    v = o.predict(rows, "absolute_cap", F(1500), 24, date(2026, 4, 11))
    assert (v.breached, v.actual) == (True, F(1500))


def test_absolute_cap_is_quiet_when_d_star_is_last_month():
    rows = daily_days([F(10**6)], datetime(2026, 3, 31))
    assert not o.predict(rows, "absolute_cap", F(1), 24, date(2026, 4, 1)).breached


def test_absolute_cap_is_quiet_without_data():
    assert not o.predict([], "absolute_cap", F(1), 24, TODAY).breached


# --- hourly_spike: the two skips (SPEC §4.5 steps 1 and 2) -------------------

def test_hourly_spike_is_quiet_without_hourly_data():
    assert not o.predict(daily_days([F(1)] * 3), "hourly_spike", F(3), 24, TODAY).breached


def test_hourly_spike_skips_hours_whose_baseline_is_not_fully_covered():
    # 20 flat hours then a 100x hour: the baseline window reaches before F.
    rows = [(T0 + k * H, "hourly", "Usage", F(1)) for k in range(20)]
    rows.append((T0 + 20 * H, "hourly", "Usage", F(100)))
    assert not o.predict(rows, "hourly_spike", F(3), 24, TODAY).breached
    # The same spike with a full day of history alerts.
    rows = [(T0 + k * H, "hourly", "Usage", F(1)) for k in range(24)]
    rows.append((T0 + 24 * H, "hourly", "Usage", F(100)))
    assert o.predict(rows, "hourly_spike", F(3), 24, TODAY).breached


def test_hourly_spike_skips_hours_with_a_non_positive_baseline():
    hours = [(T0 + 48 * H, F(100), F(0), F(0)), (T0 + 47 * H, F(100), F(-5), F(0))]
    assert not o.hourly_spike(hours, F(3)).breached


# --- composition --------------------------------------------------------------

def test_an_unknown_rule_is_an_error():
    with pytest.raises(ValueError):
        o.predict([], "no_such_rule", F(1), 24, TODAY)


# --- Known limits, pinned so they cannot change silently ---------------------

# --- Both granularities on one day: the read rule (SPEC §1) ----------------

def test_a_daily_row_on_a_day_with_hourly_rows_is_left_out():
    rows = hourly_days([F(100)] * 3) + daily_days([F(100)] * 3)
    v = o.predict(rows, "daily_threshold", F(150), 24, TODAY)
    assert (v.breached, v.actual) == (False, F(100))


def test_tax_is_never_left_out_by_the_read_rule():
    rows = hourly_days([F(100)] * 3) + [(T0 + 2 * D, "daily", "Tax", F(23))]
    assert o.predict(rows, "daily_threshold", F(123), 24, TODAY).breached


def test_an_edge_day_reads_its_daily_row():
    """SPEC §1: the first and the last hourly day are partial. When such a
    day has a daily row, the daily row is read and its hourly rows are not."""
    rows = daily_days([F(100)] * 3)
    rows += [(T0 + 2 * D + k * H, "hourly", "Usage", F(1)) for k in range(3)]
    rows.append((T0 + 3 * D, "hourly", "Usage", F(1)))
    assert o.daily_edges(rows) == {(T0 + 2 * D).date()}
    v = o.predict(rows, "daily_threshold", F(50), 24, TODAY)
    assert (v.breached, v.actual) == (True, F(100))


def test_an_edge_day_without_a_daily_row_reads_its_hourly_rows():
    rows = hourly_days([F(100)] * 3)
    assert o.daily_edges(rows) == set()
    assert o.net(rows, T0, T0 + D) == 100


def test_known_limit_a_day_beside_a_gap_in_hourly_data_reads_its_partial_hours():
    """SPEC §1: only the two edges of the whole hourly history are edges.
    Hourly data that stops and starts again leaves partial days inside."""
    rows = hourly_days([F(100)] * 3)[:-1]
    rows += [(T0 + 3 * D + k * H, "hourly", "Usage", F(100, 24)) for k in range(6)]
    rows += daily_days([F(100)] * 3, T0 + 3 * D)
    rows += hourly_days([F(100)] * 3, T0 + 6 * D)
    assert (T0 + 3 * D).date() not in o.daily_edges(rows)
    assert o.net(rows, T0 + 3 * D, T0 + 4 * D) == 25
    assert o.net(rows, T0 + 4 * D, T0 + 5 * D) == 100       # no hourly rows: daily is read


def test_known_limit_a_credit_only_daily_row_on_an_edge_day_wins():
    """SPEC §1: any non-Tax daily row makes an edge day read daily, even a
    credit alone. The day's usage, which sits in the hourly rows, is lost."""
    rows = hourly_days([F(100)] * 3) + [(T0, "daily", "Credit", F(-10))]
    assert o.net(rows, T0, T0 + D) == -10


def test_tax_only_days_count_for_the_cap_but_not_for_the_anomaly_rule():
    """SPEC §2: a day is covered when it holds a row the rule's own sum reads."""
    rows = [(T0, "hourly", "Tax", F(5)), (T0 + D, "daily", "Usage", F(0), CE)]
    assert o.coverage(rows, T0.date(), (T0 + 2 * D).date()) == 2
    assert o.coverage(rows, T0.date(), (T0 + 2 * D).date(), detect=True) == 0


def test_the_cost_explorer_fee_is_spend_on_the_bill_but_not_in_detection():
    rows = daily_days([F(100)] * 3) + [(T0 + 2 * D, "daily", "Usage", F(7), CE)]
    assert o.net(rows, T0 + 2 * D, T0 + 3 * D) == 107
    assert o.detection_net(rows, T0 + 2 * D, T0 + 3 * D) == 100


def test_hourly_spike_reads_hourly_rows_even_on_an_edge_day_with_a_daily_row():
    """SPEC §4.5: the one-granularity rule is for the daily sums only."""
    rows = [(T0 + k * H, "hourly", "Usage", F(1)) for k in range(24)]
    rows.append((T0 + 24 * H, "hourly", "Usage", F(100)))
    rows.append((T0 + D, "daily", "Usage", F(130)))
    now = T0 + 25 * H
    assert (T0 + D).date() in o.daily_edges(rows)
    assert o.predict(rows, "hourly_spike", F(3), 24, now.date(), now=now).breached


# --- Stale hourly data: the anchor (SPEC §2) --------------------------------

def stale_account():
    """Hourly data for 5 days, then daily rows only, with a $1 000 last day."""
    rows = hourly_days([F(100)] * 5)[:-1]                 # H = day 4, 23:00
    rows += daily_days([F(100)] * 7 + [F(1000)], T0 + 5 * D)
    return rows


def test_the_anchor_moves_to_daily_data_once_hourly_is_stale():
    rows = stale_account()
    h = o.newest(rows, "hourly")
    assert o.detection_anchor(rows, h + 72 * H)[0] == "hourly"     # 72 h: not yet
    assert o.detection_anchor(rows, h + 72 * H + timedelta(seconds=1))[0] == "daily"
    assert o.latest_complete_day(rows, NOW) == (T0 + 12 * D).date()
    assert o.predict(rows, "daily_threshold", F(500), 24, TODAY).breached


def test_the_anchor_stays_hourly_while_daily_data_is_not_on_a_later_day():
    rows = hourly_days([F(100)] * 5)[:-1] + daily_days([F(100)], T0 + 4 * D)
    assert o.detection_anchor(rows, NOW)[0] == "hourly"


def test_hourly_spike_is_quiet_on_the_daily_anchor():
    rows = [(T0 + k * H, "hourly", "Usage", F(1)) for k in range(24)]
    rows.append((T0 + 24 * H, "hourly", "Usage", F(100)))
    fresh = T0 + 25 * H
    assert o.predict(rows, "hourly_spike", F(3), 24, fresh.date(), now=fresh).breached
    rows += daily_days([F(24)] * 3, T0 + 2 * D)
    assert not o.predict(rows, "hourly_spike", F(3), 24, TODAY).breached


def test_percent_increase_on_the_daily_anchor_waits_for_the_partial_hourly_day():
    hourly = hourly_days([F(100)] * 5)[:-1]               # H on day 4
    early = hourly + daily_days([F(300)], T0 + 5 * D)     # D = day 5: windows reach day 4
    assert o.predict(early, "percent_increase", F(50), 24, TODAY) == o.QUIET
    later = hourly + daily_days([F(100), F(300)], T0 + 5 * D)   # D = day 6
    v = o.predict(later, "percent_increase", F(50), 24, TODAY)
    assert (v.breached, v.actual) == (True, F(200))


def weekday_levels(weekend: F, days: int, start=T0):
    return [F(100) if (start + i * D).weekday() < 5 else weekend for i in range(days)]


@pytest.mark.parametrize("theta", [F(30), F(15), F(5)])
def test_6a_the_monday_alert_fires_exactly_up_to_the_bound(theta):
    rho = (7 / (1 + theta / 100) - 5) / 2
    monday = 15  # T0 + 14 days is a Monday; 15 levels make it the judged day
    at = o.predict(hourly_days(weekday_levels(100 * rho, monday)), "daily_anomaly",
                   theta, 24, TODAY)
    above = o.predict(hourly_days(weekday_levels(100 * rho + F(1, 100), monday)),
                      "daily_anomaly", theta, 24, TODAY)
    assert at.breached and not above.breached


def test_6a_a_weekend_with_no_rows_is_a_gap_and_monday_is_quiet():
    rows = [r for r in hourly_days(weekday_levels(F(0), 15))
            if (r[0] - T0) // D >= 15 or r[0].weekday() < 5]
    assert not o.predict(rows, "daily_anomaly", F(30), 24, TODAY).breached


def test_6a_a_step_just_before_a_weekend_alerts_again_on_monday():
    # $100 a day, then from Thursday 12 March: $150 on weekdays, $90 on weekends.
    levels = [F(100) if i < 10 else (F(150) if (T0 + i * D).weekday() < 5 else F(90))
              for i in range(15)]
    fired = [(T0 + (n - 1) * D).strftime("%a %d")
             for n in range(8, 16)
             if o.predict(hourly_days(levels[:n]), "daily_anomaly", F(30), 24, TODAY).breached]
    assert fired == ["Thu 12", "Mon 16"]


def test_after_the_switch_the_partial_hourly_day_leaves_the_daily_windows():
    """SPEC §2: on the daily anchor, the last hourly day without a daily row
    is left out of the daily rules, sum and count. Flat spend stays quiet."""
    rows = hourly_days([F(100)] * 10)[:-1]
    rows += [(T0 + 10 * D + k * H, "hourly", "Usage", F(100, 24)) for k in range(6)]
    for n in range(1, 10):
        acct = rows + daily_days([F(100)] * n, T0 + 11 * D)
        now = T0 + (12 + n) * D
        for theta in (F(5), F(15), F(30)):
            assert not o.predict(acct, "daily_anomaly", theta, 24, now.date(), now=now).breached
    acct = rows + daily_days([F(100)] * 9, T0 + 11 * D)
    now = T0 + 21 * D
    assert o.partial_hourly_day(acct, now) == (T0 + 10 * D).date()
    assert o.coverage(acct, (T0 + 10 * D).date(), (T0 + 11 * D).date(), detect=True,
                      leave_out_day=o.partial_hourly_day(acct, now)) == 0


def test_the_left_out_hourly_day_loses_its_hourly_tax_too():
    """SPEC §2: the exception to "Tax is never left out"."""
    rows = hourly_days([F(100)] * 3)[:-1] + [(T0 + 2 * D + H, "hourly", "Tax", F(9))]
    rows += daily_days([F(100)] * 5, T0 + 3 * D)
    now = T0 + 9 * D
    day = o.partial_hourly_day(rows, now)
    assert day == (T0 + 2 * D).date()
    assert o.net(rows, T0 + 2 * D, T0 + 3 * D) == 109
    assert o.net(rows, T0 + 2 * D, T0 + 3 * D, leave_out_day=day) == 0


def test_after_the_switch_a_last_hourly_day_with_a_daily_row_reads_the_daily_row():
    rows = hourly_days([F(100)] * 10)[:-1]
    rows += [(T0 + 10 * D + k * H, "hourly", "Usage", F(100, 24)) for k in range(6)]
    rows += daily_days([F(100)] * 5, T0 + 10 * D)
    now = T0 + 20 * D
    assert o.partial_hourly_day(rows, now) is None
    assert o.net(rows, T0 + 10 * D, T0 + 11 * D) == 100


def test_the_hourly_anchor_drops_no_day():
    assert o.partial_hourly_day(hourly_days([F(1)] * 3), NOW) is None
    assert o.partial_hourly_day([], NOW) is None
    assert o.partial_hourly_day(daily_days([F(1)] * 3), NOW) is None


# --- The daily anchor never judges today (SPEC §2, §4.6) -------------------

def daily_account(today_amount, days=10):
    """Daily rows for `days` whole days, then a row for today, T0 + days."""
    rows = daily_days([F(100)] * days + [F(today_amount)])
    return rows, T0 + days * D


def test_on_daily_data_d_star_is_yesterday_while_todays_row_is_partial():
    rows, today = daily_account(10)
    now = today + 3 * H
    assert o.latest_complete_day(rows, now) == (today - D).date()
    assert o.latest_complete_day(rows, today + D) == today.date()


def test_same_day_threshold_fires_on_money_already_spent():
    rows, today = daily_account(500)
    now = today + 3 * H
    v = o.predict(rows, "daily_threshold", F(400), 24, now.date(), now=now)
    assert (v.breached, v.actual, v.judged_day) == (True, F(500), today.date())
    v = o.predict(rows, "daily_threshold", F(600), 24, now.date(), now=now)
    assert (v.breached, v.judged_day) == (False, today.date())


def test_a_breach_on_d_star_wins_over_the_same_day_check():
    rows, today = daily_account(500)
    now = today + 3 * H
    v = o.predict(rows, "daily_threshold", F(100), 24, now.date(), now=now)
    assert (v.breached, v.judged_day) == (True, (today - D).date())


def test_an_alerted_day_is_not_judged_again():
    rows, today = daily_account(500)
    now = today + 3 * H
    yesterday = (today - D).date()
    v = o.predict(rows, "daily_threshold", F(100), 24, now.date(), now=now,
                  alerted=frozenset({yesterday}))
    assert (v.breached, v.judged_day) == (True, today.date())
    v = o.predict(rows, "daily_threshold", F(100), 24, now.date(), now=now,
                  alerted=frozenset({yesterday, today.date()}))
    assert v == o.QUIET


def test_there_is_no_same_day_check_on_the_hourly_anchor():
    rows = hourly_days([F(100)] * 3) + daily_days([F(500)], T0 + 3 * D)
    now = T0 + 3 * D + 3 * H
    v = o.predict(rows, "daily_threshold", F(400), 24, now.date(), now=now)
    assert (v.breached, v.judged_day) == (False, (T0 + 2 * D).date())


def test_there_is_no_same_day_check_for_the_anomaly_rule():
    rows, today = daily_account(10**6)
    now = today + 3 * H
    assert not o.predict(rows, "daily_anomaly", F(30), 24, now.date(), now=now).breached


def test_same_day_cap_counts_the_month_spent_without_projecting():
    start = datetime(2026, 4, 1)
    rows = daily_days([F(100)] * 2 + [F(900)], start)     # 1st, 2nd, and today the 3rd
    now = datetime(2026, 4, 3, 5)
    v = o.predict(rows, "absolute_cap", F(1100), 24, now.date(), now=now)
    assert (v.breached, v.actual, v.judged_day) == (True, F(1100), date(2026, 4, 3))


def test_same_day_cap_on_the_first_reads_only_today():
    rows = daily_days([F(10**6)] * 3 + [F(50)], datetime(2026, 3, 29))
    now = datetime(2026, 4, 1, 5)
    assert not o.predict(rows, "absolute_cap", F(51), 24, now.date(), now=now).breached
    assert o.predict(rows, "absolute_cap", F(50), 24, now.date(), now=now).breached


def test_percent_increase_on_daily_data_ends_its_window_at_todays_midnight():
    rows, today = daily_account(10**6, days=4)
    rows[-2] = (rows[-2][0], "daily", "Usage", F(300))      # yesterday
    now = today + 3 * H
    v = o.predict(rows, "percent_increase", F(100), 24, now.date(), now=now)
    assert (v.breached, v.actual) == (True, F(200))


def test_today_must_be_the_day_of_now():
    with pytest.raises(ValueError):
        o.predict([], "daily_threshold", F(1), 24, TODAY, now=NOW + D)


# --- Boundaries the mutation check found unpinned ----------------------------

def test_daily_anomaly_judges_at_exactly_five_covered_days():
    assert o.daily_anomaly(F(130), F(500), 5, None, F(30)).breached
    assert o.daily_anomaly(F(130), F(400), 4, None, F(30)) == o.QUIET
    rows = [r for r in hourly_days([F(100)] * 7 + [F(1000)])
            if (r[0] - T0) // D not in (0, 1)]          # 5 of the 7 days before d* covered
    assert o.predict(rows, "daily_anomaly", F(30), 24, TODAY).breached


def test_absolute_cap_judges_d_star_on_the_first_of_the_month():
    rows = daily_days([F(500)], datetime(2026, 4, 1)) + daily_days([F(1)], datetime(2026, 4, 2))
    now = datetime(2026, 4, 2, 5)
    v = o.predict(rows, "absolute_cap", F(500), 24, now.date(), now=now)
    assert (v.breached, v.judged_day) == (True, date(2026, 4, 1))


def test_refunds_are_left_out_of_detection_but_not_of_the_bill():
    rows = daily_days([F(100)] * 3) + [(T0 + 2 * D, "daily", "Refund", F(-40))]
    assert o.detection_net(rows, T0 + 2 * D, T0 + 3 * D) == 100
    assert o.net(rows, T0 + 2 * D, T0 + 3 * D) == 60


# --- percent_increase reports its effective window (SPEC §4.3) --------------

def test_percent_increase_reports_the_effective_window():
    rows = daily_days([F(100)] * 9 + [F(200)])
    v = o.predict(rows, "percent_increase", F(50), 6, TODAY)
    assert (v.breached, v.window_hours) == (True, 24)


def test_a_daily_window_of_36_hours_is_judged_as_48():
    flat = o.predict(daily_days([F(100)] * 10), "percent_increase", F(30), 36, TODAY)
    assert (flat.breached, flat.actual, flat.window_hours) == (False, 0, 48)
    spike = o.predict(daily_days([F(100)] * 8 + [F(200)] * 2), "percent_increase", F(30), 36, TODAY)
    assert (spike.breached, spike.actual, spike.window_hours) == (True, 100, 48)


@pytest.mark.parametrize("w, eff", [(1, 24), (24, 24), (25, 48), (49, 72), (720, 720)])
def test_the_daily_window_rounds_up_to_whole_days(w, eff):
    start = datetime(2026, 1, 1)  # 90 days, the last one is yesterday
    v = o.predict(daily_days([F(100)] * 60 + [F(300)] * 30, start), "percent_increase", F(30), w, TODAY)
    assert v.window_hours == eff


def test_known_limit_a_gap_in_hourly_data_reads_as_free_hours():
    rows = [(T0 + k * H, "hourly", "Usage", F(10)) for k in range(24)]
    rows += [(T0 + D + (18 + k) * H, "hourly", "Usage", F(10)) for k in range(6)]
    rows.append((T0 + 2 * D, "hourly", "Usage", F(10)))
    now = T0 + 2 * D + H
    v = o.predict(rows, "hourly_spike", F(3), 24, now.date(), now=now)
    assert (v.breached, v.actual) == (True, 4)


def test_known_limit_a_cost_explorer_fee_row_moves_newest_data():
    rows = hourly_days([F(100)] * 3) + [(T0 + 5 * D, "hourly", "Usage", F(0), CE)]
    assert o.latest_complete_day(rows, T0 + 5 * D) == (T0 + 4 * D).date()
    assert o.predict(rows, "daily_threshold", F(1), 24, TODAY).actual == 0


def test_known_limit_an_unknown_record_type_counts_as_spend():
    rows = hourly_days([F(100)] * 8)
    rows.append((T0 + 7 * D, "hourly", "Fee", F(1000)))
    assert o.predict(rows, "daily_anomaly", F(30), 24, TODAY).breached


def test_known_limit_a_fee_on_the_1st_swells_the_cap_projection():
    first = datetime(2026, 4, 1)
    rows = [(first, "daily", "Fee", F(500))]
    rows += [(first + k * D, "daily", "Usage", F(10)) for k in range(3)]
    v = o.predict(rows, "absolute_cap", F(1000), 24, date(2026, 4, 4), now=datetime(2026, 4, 4, 1))
    assert (v.breached, v.actual) == (True, 5300)


def test_known_limit_a_negative_record_type_eats_the_baseline():
    rows = [(T0 + k * H, "hourly", t, F(10) if t == "Usage" else F(-9999, 1000))
            for k in range(48) for t in ("Usage", "SavingsPlanNegation")]
    rows.append((T0 + 48 * H, "hourly", "Usage", F(1)))
    now = T0 + 49 * H
    v = o.predict(rows, "hourly_spike", F(3), 24, now.date(), now=now)
    assert (v.breached, v.actual) == (True, 1000)


def test_known_limit_a_missing_day_in_the_earlier_window_reads_as_free():
    rows = [r for r in daily_days([F(100)] * 14) if r[0] not in (T0 + D, T0 + 2 * D)]
    now = T0 + 14 * D + H
    v = o.predict(rows, "percent_increase", F(30), 168, now.date(), now=now)
    assert (v.breached, v.actual) == (True, 40)


def test_known_limit_a_fee_or_credit_before_the_first_usage_starts_the_hourly_clock():
    for early in [(T0, "hourly", "Usage", F(1, 100), CE), (T0, "hourly", "Credit", F(-1))]:
        rows = [early] + [(T0 + k * H, "hourly", "Usage", F(10)) for k in range(18, 25)]
        now = T0 + 25 * H
        v = o.predict(rows, "hourly_spike", F(3), 24, now.date(), now=now)
        assert (v.breached, v.actual) == (True, 4)


def test_known_limit_a_job_that_runs_once_a_month_alerts_every_month():
    levels = [F(100)] * 45
    levels[10] = levels[40] = F(1000)
    rows = daily_days(levels)
    for day in (10, 40):
        now = T0 + (day + 1) * D + H
        v = o.predict(rows[:day + 1], "daily_anomaly", F(30), 24, now.date(), now=now)
        assert (v.breached, v.judged_day) == (True, (T0 + day * D).date())


# --- hourly_spike: the scan, the baseline and "the same hour yesterday" (SPEC §4.5)

def three_days_hourly(levels):
    """72 hourly rows at $10, with the given hours replaced."""
    return [(T0 + k * H, "hourly", "Usage", levels.get(k, F(10))) for k in range(72)]


def spike_at(levels):
    now = T0 + 72 * H
    return o.predict(three_days_hourly(levels), "hourly_spike", F(3), 24, now.date(), now=now)


def test_the_scan_reaches_the_sixth_newest_hour_and_no_further():
    assert spike_at({66: F(100)}).judged_hour == T0 + 66 * H
    assert not spike_at({65: F(100)}).breached


def test_the_baseline_is_24_hours_and_yesterday_is_24_hours_back():
    # The hour 24 h before the spike costs $240. It lifts the average to
    # 470/24 and the bar to twice that, so $100 reads 2.55x: quiet.
    # A 23-hour baseline or a 23-hour offset would leave that hour out
    # and the spike would fire.
    assert not spike_at({71: F(100), 47: F(240)}).breached
    assert spike_at({71: F(100)}).breached


# --- percent_increase waits for history to reach the earlier window (SPEC §4.3)

def hourly_flat(hours, start=T0):
    return [(start + k * H, "hourly", "Usage", F(10)) for k in range(hours)]


def judge_hourly(rows, w=24):
    now = max(r[0] for r in rows) + H
    return o.predict(rows, "percent_increase", F(30), w, now.date(), now=now)


def judge_daily(rows, w=168):
    now = max(r[0] for r in rows) + D + H
    return o.predict(rows, "percent_increase", F(30), w, now.date(), now=now)


def test_a_new_hourly_account_is_quiet_until_two_windows_of_history():
    assert judge_hourly(hourly_flat(25)) == o.QUIET
    assert judge_hourly(hourly_flat(47)) == o.QUIET


def test_history_reaching_exactly_two_windows_back_is_judged():
    v = judge_hourly(hourly_flat(48))
    assert (v.breached, v.actual, v.window_hours) == (False, 0, 24)


def test_a_new_daily_account_is_quiet_until_two_windows_of_history():
    assert judge_daily(daily_days([F(100)] * 8)) == o.QUIET
    assert judge_daily(daily_days([F(100)] * 13)) == o.QUIET
    v = judge_daily(daily_days([F(100)] * 7 + [F(200)] * 7))
    assert (v.breached, v.actual) == (True, 100)


def test_on_the_hourly_anchor_daily_history_does_not_count():
    rows = daily_days([F(240)] * 90, T0 - 90 * D) + hourly_flat(25)
    assert judge_hourly(rows) == o.QUIET


def test_an_edge_day_read_from_daily_does_not_start_hourly_history():
    rows = [(T0, "daily", "Usage", F(240))] + hourly_flat(48)
    assert judge_hourly(rows) == o.QUIET
    assert judge_hourly(hourly_flat(48)) != o.QUIET


def test_a_credit_or_fee_row_does_not_start_history():
    usage = daily_days([F(100)] * 13, T0 + D)
    assert judge_daily(usage + [(T0, "daily", "Credit", F(-50))]) == o.QUIET
    assert judge_daily(usage + [(T0, "daily", "Usage", F(1), CE)]) == o.QUIET
    assert judge_daily(usage + [(T0, "daily", "Usage", F(100))]) != o.QUIET
