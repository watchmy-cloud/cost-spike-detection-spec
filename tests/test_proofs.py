"""PROOFS.md, checked. Section numbers match the document."""
from datetime import date, datetime, timedelta
from fractions import Fraction as F

import pytest

from reference import oracle as o

H = timedelta(hours=1)
D = timedelta(days=1)
T0 = datetime(2026, 3, 10, 0, 0)


def flat_hourly(rate: F, hours: int, start: datetime = T0) -> list[o.Row]:
    return [(start + k * H, "hourly", "Usage", rate) for k in range(hours)]


# §1 totality ----------------------------------------------------------------

@pytest.mark.parametrize("yesterday", [F(-5), F(0), F(1, 1000), F(10**6)])
def test_1_hourly_spike_bar_is_positive_for_any_yesterday(yesterday):
    assert o.spike_bar(F(1, 24), yesterday) > 0


def test_1_daily_anomaly_quiet_rather_than_divide_by_a_non_positive_mean():
    assert o.daily_anomaly(F(10), F(0), 7, F(0), F(30)) == o.QUIET
    assert o.daily_anomaly(F(10), F(-7), 7, None, F(30)) == o.QUIET


# §2 ----------------------------------------------------------------------------

def test_2_negative_previous_window_would_invert_a_real_increase():
    assert (F(50) - F(-10)) / F(-10) * 100 == -600
    assert o.percent_increase(F(50), F(-10), F(50)) == o.QUIET
    assert o.percent_increase(F(50), F(0), F(50)) == o.QUIET


def test_2a_daily_rows_clamp_the_window_to_24h():
    rows = [(T0 + k * D, "daily", "Usage", F(100)) for k in range(6)]
    rows.append((T0 + 6 * D, "daily", "Usage", F(200)))
    v = o.predict(rows, "percent_increase", F(50), 6, date(2026, 3, 20))
    assert v.breached and v.actual == 100


# §3 ----------------------------------------------------------------------------

def test_3_projection_dominates_month_to_date_and_is_the_reported_number():
    v = o.absolute_cap(F(1100), 20, date(2026, 6, 20), F(1000))
    assert (v.breached, v.actual, v.over_usd) == (True, F(1650), F(650))


@pytest.mark.parametrize("c", range(3, 31))
def test_3_projection_is_never_below_mtd(c):
    v = o.absolute_cap(F(500), c, date(2026, 6, 15), F(10**9))
    assert v.actual >= 500


def test_3_low_data_still_fires_on_actual_breach_but_does_not_project():
    v = o.absolute_cap(F(1200), 2, date(2026, 6, 2), F(1000))
    assert (v.breached, v.actual) == (True, F(1200))
    assert not o.absolute_cap(F(900), 2, date(2026, 6, 2), F(1000)).breached


# §4–§6: daily_anomaly on constructed series ------------------------------------

def series(levels: list[F]) -> list[o.Row]:
    """Daily totals, oldest first, as hourly rows: 23 hours at level/24 and
    one at level - 23*level/24 keeps each day's sum exact. A partial final
    day makes the last listed day the latest COMPLETE one."""
    rows: list[o.Row] = []
    for i, lvl in enumerate(levels):
        rows += flat_hourly(lvl / 24, 24, T0 + i * D)
    rows.append((T0 + len(levels) * D, "hourly", "Usage", F(1)))  # partial day
    return rows


def judge(levels, theta=F(30)):
    return o.predict(series(levels), "daily_anomaly", theta, 24, date(2026, 4, 1))


def test_4_a_step_change_alerts_exactly_once():
    a, b = F(100), F(150)
    base = [a] * 7
    verdicts = [judge(base + [b] * (j + 1)).breached for j in range(4)]
    assert verdicts == [True, False, False, False]


def test_4_the_mean_alone_would_have_fired_three_times():
    a, b = F(100), F(150)
    pis = []
    for j in range(4):
        v = judge([a] * 7 + [b] * (j + 1))
        pis.append(v.actual)
    assert [p >= 30 for p in pis] == [True, True, True, False]
    assert [o.round2(p) for p in pis] == [F(50), F(40), F(3125, 100), F(2353, 100)]


def test_5_a_compounding_ramp_alerts_every_day_at_share_one_third():
    g = F(29, 100)
    levels = [F(10) * (1 + g) ** k for k in range(20)]
    for n in range(8, 21):
        v = judge(levels[:n], theta=F(30))
        assert v.breached, n


def test_5_the_same_ramp_is_silent_if_the_gate_demands_the_full_dial(monkeypatch):
    monkeypatch.setattr(o, "SHARE", F(1))
    g = F(29, 100)
    levels = [F(10) * (1 + g) ** k for k in range(21)]
    for n in range(8, 22):
        v = judge(levels[:n], theta=F(30))
        assert not v.breached and v.actual > 140, n
    assert levels[20] > 1600


def test_6_one_dip_does_not_reopen_the_plateau():
    a, b, delta = F(100), F(150), F(13, 100)
    s0 = judge([a] * 7 + [b])
    s1 = judge([a] * 7 + [b, b * (1 - delta)])
    s2 = judge([a] * 7 + [b, b * (1 - delta), b])
    assert (s0.breached, s1.breached, s2.breached) == (True, False, False)
    assert o.round2(s2.actual) == F(3453, 100)  # π ≥ 30: only the gate holds it


def test_6_with_a_one_day_peak_the_return_fires_again():
    a, b, delta = F(100), F(150), F(13, 100)
    v = o.daily_anomaly(b, 5 * a + b + b * (1 - delta), 7, None, F(30),
                        recent_peak=b * (1 - delta))
    assert v.breached


# §7 ----------------------------------------------------------------------------

def test_7_dividing_by_seven_manufactures_a_40_percent_alert_on_flat_spend():
    T, c = F(100), 5
    sum7 = T * c
    assert o.daily_anomaly(T, sum7, c, None, F(30)).actual == 0
    # The same week fed in as if all 7 days were covered: the fixed divisor.
    v = o.daily_anomaly(T, sum7, 7, None, F(30))
    assert v.breached and v.actual == 40


def test_7_below_five_covered_days_the_rule_refuses_to_judge():
    assert o.daily_anomaly(F(10**6), F(4), 4, None, F(30)) == o.QUIET


# §8 ----------------------------------------------------------------------------

def test_8a_the_tax_lump_would_read_as_166x_on_flat_spend():
    r = F(1)
    rows = flat_hourly(r, 48, T0)
    rows.append((T0 + 47 * H, "hourly", "Tax", 720 * F(23, 100) * r))
    with_tax = o.hourly_net(rows, T0 + 47 * H, T0 + 48 * H) / r
    assert with_tax >= 166
    assert not o.predict(rows, "hourly_spike", F(3), 24, date(2026, 3, 20)).breached


def test_8b_a_fully_credited_account_is_quiet_not_a_thousandfold_spike():
    r = F(1, 32)
    rows = flat_hourly(r, 72, T0)
    for d in range(3):
        rows.append((T0 + d * D, "hourly", "Credit", -24 * r))
    v = o.predict(rows, "hourly_spike", F(3, 2), 24, date(2026, 3, 20))
    assert not v.breached
    net_baseline = o.hourly_net(rows, T0 + 47 * H, T0 + 71 * H)
    assert net_baseline == 0  # the NET window a pre-exclusion rule divided by


@pytest.mark.parametrize("eps", [F(1, 100), F(1, 10**6)])
def test_8b_a_rounding_residue_reads_12r_over_eps_at_an_ordinary_hour(eps):
    r = F(1)
    hour = [(T0 + 29 * H, r, eps, r)]            # 05:00: yesterday's hour is plain usage
    v = o.hourly_spike(hour, F(3))
    assert v.breached and v.actual == 12 * r / eps


# §9 ----------------------------------------------------------------------------

def lump_series(r: F, L: F, days: int, tau: int = 23) -> list[o.Row]:
    rows = flat_hourly(r, 24 * days, T0)
    return [(t, g, rt, L if (t - T0) // H % 24 == tau and (t - T0) // D >= 1 else a)
            for t, g, rt, a in rows]


def spike_at_latest(rows, theta):
    return o.predict(rows, "hourly_spike", theta, 24, date(2026, 3, 20))


@pytest.mark.parametrize("L_over_r", [F(3), F(5), F(7)])
def test_9_a_recurring_lump_between_theta_and_the_ceiling_alerts_once(L_over_r):
    r = F(1)
    first = spike_at_latest(lump_series(r, L_over_r * r, 2), F(3))
    echo = spike_at_latest(lump_series(r, L_over_r * r, 3), F(3))
    assert first.breached and first.actual == L_over_r
    assert not echo.breached


def test_9_the_echo_threshold_is_23_theta_r_over_12_minus_theta():
    r, theta = F(1), F(3)
    L_star = 23 * theta * r / (12 - theta)
    assert L_star == F(23, 3)
    assert spike_at_latest(lump_series(r, L_star, 3), theta).breached
    assert not spike_at_latest(lump_series(r, L_star - F(1, 100), 3), theta).breached


def test_9_without_the_term_a_3_29x_lump_fires_forever(monkeypatch):
    r, theta = F(1), F(3)
    L = F(33, 10)
    echo = [(T0 + 47 * H, L, 23 * r + L, L)]
    assert not o.hourly_spike(echo, theta).breached   # with the term: m = L/2A ≈ 1.5
    monkeypatch.setattr(o, "LIFT", F(1))              # B = A: the plain average
    assert o.hourly_spike(echo, theta).breached


def test_9_at_theta_1_every_echo_passes_the_multiple(monkeypatch):
    """Why PROOFS.md assumes θ > 1 for hourly_spike: at θ = 1 the echo
    passes m ≥ θ, and only the dollar minimum (x − B = 0) holds it back."""
    rows = lump_series(F(1), F(3, 2), 3)
    assert not spike_at_latest(rows, F(1)).breached
    monkeypatch.setattr(o, "MIN_OVER_USD", F(0))
    assert spike_at_latest(rows, F(1)).breached
    assert not spike_at_latest(rows, F(11, 10)).breached


@pytest.mark.parametrize("over,fires", [(F(49, 100), False), (F(1, 2), True)])
def test_the_dollar_minimum(over, fires):
    """SPEC.md §3: a relative rule fires only $0.50 or more over its baseline."""
    assert o.daily_anomaly(F(2) + over, F(14), 7, None, F(15)).breached is fires
    assert o.percent_increase(F(2) + over, F(2), F(20)).breached is fires
    # 4x on a tiny bar is quiet; the same 4x on a bar of dollars fires.
    assert not o.hourly_spike([(T0, F(4, 10), F(24, 10), F(0))], F(3)).breached
    assert o.hourly_spike([(T0, F(40), F(240), F(0))], F(3)).breached


# §10 ---------------------------------------------------------------------------

@pytest.mark.parametrize("yesterday", [F(0), F(1), F(46), F(150), F(10**9)])
def test_10_an_hour_at_lift_times_theta_times_the_average_always_fires(yesterday):
    A, theta = F(4618, 100), F(3)
    x = o.LIFT * theta * A
    assert o.hourly_spike([(T0, x, 24 * A, yesterday)], theta).breached
    assert not o.hourly_spike([(T0, x - F(1, 10**6), 24 * A, F(10**9))], theta).breached


def test_10_the_doubling_backup_job_fires_only_with_the_clamp(monkeypatch):
    r = F(1000, 24)
    A = (23 * r + 150) / 24
    assert o.round2(A) == F(4618, 100)
    clamped = F(300) / o.spike_bar(A, F(150))
    assert clamped >= 3 and o.round2(clamped) == F(325, 100)
    hour = [(T0, F(300), 24 * A, F(150))]
    assert o.hourly_spike(hour, F(3)).breached
    monkeypatch.setattr(o, "LIFT", F(10**9))       # no ceiling: B = max(A, Y)
    assert not o.hourly_spike(hour, F(3)).breached
    assert F(300) / o.spike_bar(A, F(150)) == 2
    day = 23 * r + 300
    v = o.daily_anomaly(day, 6 * 1000 + 23 * r + 150, 7, None, F(30), 23 * r + 150)
    assert not v.breached and o.round2(v.actual) == F(2392, 100)


# §11 ---------------------------------------------------------------------------

@pytest.mark.parametrize("y", [F(-3), F(0), F(1, 2), F(1)])
def test_11a_an_ordinary_yesterday_leaves_the_plain_average(y):
    assert o.spike_bar(F(1), y) == 1


@pytest.mark.parametrize("y", [F(-3), F(0), F(1), F(3, 2), F(2), F(50)])
def test_11b_the_term_can_only_silence(y):
    A = F(1)
    for x in (F(-1), F(3, 2), F(5, 2), F(4)):
        for theta in (F(3, 2), F(2), F(3)):
            with_y = o.hourly_spike([(T0, x, 24 * A, y)], theta).breached
            plain = o.hourly_spike([(T0, x, 24 * A, F(0))], theta).breached
            assert plain or not with_y


# §12 ---------------------------------------------------------------------------

def test_12_judged_hour_is_the_worst_multiple_not_the_most_dollars():
    h = T0 + 48 * H
    hours = [
        (h, F(60), F(24 * 20), F(40)),         # 60 / 40 = 1.5×, most dollars
        (h - H, F(10), F(24 * 2), F(0)),       # 10 / 2  = 5×,   worst multiple
    ]
    v = o.hourly_spike(hours, F(3, 2))
    assert v.judged_hour == h - H and v.actual == 5


def test_12_ties_go_to_the_more_recent_hour():
    h = T0 + 48 * H
    hours = [(h, F(6), F(48), F(0)), (h - H, F(6), F(48), F(0))]
    assert o.hourly_spike(hours, F(3)).judged_hour == h


# §13 ---------------------------------------------------------------------------

def test_13_exactly_at_the_limit_fires():
    assert o.daily_threshold(F(100), F(100)).breached
    assert o.percent_increase(F(150), F(100), F(50)).breached
    assert o.absolute_cap(F(300), 3, date(2026, 6, 3), F(3000)).breached
    assert o.hourly_spike([(T0, F(3), F(24), F(0))], F(3)).breached
    assert o.daily_anomaly(F(130), F(700), 7, None, F(30), F(100)).breached


def test_13_a_hair_below_is_quiet():
    eps = F(1, 10**6)
    assert not o.daily_threshold(F(100) - eps, F(100)).breached
    assert not o.percent_increase(F(150) - eps, F(100), F(50)).breached
    assert not o.absolute_cap(F(300) - eps, 3, date(2026, 6, 3), F(3000)).breached
    assert not o.absolute_cap(F(3000) - eps, 2, date(2026, 6, 2), F(3000)).breached
    assert not o.hourly_spike([(T0, F(3) - eps, F(24), F(0))], F(3)).breached
    assert not o.daily_anomaly(F(130) - eps, F(700), 7, None, F(30), F(100)).breached


def test_13_the_still_rising_gate_fires_exactly_at_a_third_of_theta():
    peak = F(1300, 11)                       # 130 is exactly +10 % over it
    assert o.daily_anomaly(F(130), F(700), 7, None, F(30), peak).breached
    assert not o.daily_anomaly(F(130), F(700), 7, None, F(30), peak + F(1, 10**6)).breached


# Rounding policy (SPEC.md §6) -----------------------------------------------------

def test_round2_is_half_up_on_the_exact_value():
    assert o.round2(F(431, 200)) == F(216, 100)      # 2.155 → 2.16, not 2.15
    assert o.round2(F(431, 200) - F(215, 100)) == F(1, 100)
    assert o.round2(F(-5, 1000)) == F(-1, 100)
