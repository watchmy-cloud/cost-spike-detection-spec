# Proofs

What the rules in `SPEC.md` guarantee. Each theorem is also a test in
`tests/`, run against `reference/oracle.py` in exact rational arithmetic.
Notation as in `SPEC.md`. `LIFT = 2`, `SHARE = 1/3`, `K = 2` unless stated.

Throughout, `θ > 0` for the percentage and dollar rules, and `θ > 1` for
`hourly_spike`. A spike of 1× or less is not a spike. The strictest dial we
ship is 1.5×.

The three relative rules also carry a dollar minimum, `MIN_OVER_USD`
(`SPEC.md` §3): a window that does not run at least $0.50 over its
baseline never fires. It is one more `∧` in each firing condition, so it
can only turn a firing case quiet. Every theorem below that concludes
"fires" assumes the window clears it; every "quiet" holds as stated.

---

## 1. Totality — every division is defined

**Theorem 1.** No rule divides by zero or by a negative number.

*Proof.* Rule by rule.

- `daily_anomaly`: the baseline `A` is used only after it has been checked
  positive (7-day mean, else 30-day mean, else quiet). The gate divides by
  `P` only in the branch `P > 0`.
- `percent_increase`: `π` is computed only after the guard `Prev ≤ 0 → quiet`.
- `absolute_cap`: the projection `M / c · DIM` is computed only when
  `c ≥ MIN_PROJECTION_DAYS = 3`.
- `hourly_spike`: `m_h = x_h / B_h` is computed only after the skip
  `S_h ≤ 0`, so `A_h = S_h / 24 > 0`. Then `B_h = max(A_h, ·) ≥ A_h > 0`.
  The **max** is what keeps `B_h` positive, not anything about `Y_h`. A zero
  or negative `Y_h`, from a missing row or a credited hour, needs no special
  case. ∎

---

## 2. Why a non-positive previous window is quiet

**Theorem 2.** In `percent_increase`, if `Prev < 0` and `Cur > Prev`, then
`(Cur − Prev) / Prev < 0`: a genuine increase reports as a decrease.

*Proof.* The numerator is positive and the denominator negative. ∎

Example. `Prev = −$10`, a credited window. `Cur = $50`. The formula gives
`−600 %`. The guard makes that quiet instead of wrong. `Prev = 0` is undefined
and quiet for the same reason.

**Lemma 2a (daily-anchor window).** On the daily anchor, the windows the
rule judges hold only daily rows: any day that still holds hourly rows makes
the rule quiet first (`day(H) ≥ day(A − 2W)`, `SPEC.md` §4.3). Every daily
row timestamp is a midnight, and so is the anchor `A`: `D + 24h`, or
today's midnight. With a window `W < 24h`, the window `[A − W, A)` holds no
midnight, so no row timestamp. Hence `Cur = 0` and the rule would be judging
empty sets. Rounding `W` up to a whole number of days, at least one, makes each window
hold the same number of midnights, at least one. ∎

---

## 3. Why the projection, not the month-to-date, is the trigger and the number

**Theorem 3.** In `absolute_cap` with `c ≥ 1` covered days in the current
month and `M ≥ 0`: `P = M / c · DIM ≥ M`. For `M > 0`, equality holds iff
`c = DIM`.

*Proof.* `c` counts distinct days of the current month up to `d*`, so
`c ≤ DIM`, and `DIM / c ≥ 1`. ∎

**Corollary.** For `M ≥ 0`, `{M ≥ θ} ⊆ {P ≥ θ}`. Checking the month-to-date
instead of the projection once `c ≥ 3` can only miss alerts; and when the
projection is what breaches, reporting `M` understates by the factor
`DIM / c`.

Example. Day 20 of a 30-day month, `M = $1 100`, `θ = $1 000`. The right
alert says "on track for **$1 650**", $650 over the cap. A version that
returned as soon as `M ≥ θ` said $1 100 and $100 over. Right decision, number
wrong by $550. That is the class of defect the tests in §14 exist to catch.

Below 3 covered days we withhold the projection. One day times 31 is a guess.
But `M ≥ θ` still fires and reports `M`, because spend already past the cap is
a fact. For `M < 0`, a fully credited month, both `P` and `M` are negative and
the rule is quiet for every `θ > 0`.

---

## 4. A step change alerts once

Setting: spend at level `a > 0` per day for at least 7 days, then level
`b > a` from day `s` onward. Full coverage. No other change.

**Theorem 4.** `daily_anomaly(θ)` fires on day `s` iff
`(b − a) / a · 100 ≥ θ`, and is quiet on every day `s + j`, `j ≥ 1`.

*Proof.* Day `s`: the 7-day window holds seven days at `a`, so `A = a` and
`π = (b − a) / a · 100`. The peak `P = max(a, a) = a`, and the gate
`(T − P) / P · 100 = π ≥ θ ≥ θ · SHARE`. So the gate is implied by the mean
test and the rule fires iff `π ≥ θ`.

Day `s + j`, `j ≥ 1`: `T = b` and yesterday is `b`, so `P = max(b, ·) = b`
and the gate reads `(b − b) / b · 100 = 0 < θ · SHARE`. Quiet, regardless of
`π`. ∎

**What the gate buys.** Without it, on day `s + j` for `1 ≤ j ≤ 6` the mean
is `A_j = (j·b + (7 − j)·a) / 7 < b`. So `π_j > 0`, falling as `j` grows, and
the rule re-fires every morning while `π_j ≥ θ`. With `a = 100`, `b = 150`,
`θ = 30 %`:

| day | `A` | `π` | mean-only rule | with the gate |
|---|---|---|---|---|
| `s` | 100.00 | +50.0 % | fires | **fires** |
| `s+1` | 107.14 | +40.0 % | fires | quiet |
| `s+2` | 114.29 | +31.3 % | fires | quiet |
| `s+3` | 121.43 | +23.5 % | quiet | quiet |

Three alerts for one event under the mean alone. One with the gate. At a
stricter dial the mean alone fires all week.

---

## 5. A compounding ramp stays visible

Setting: `T_d = (1 + g)^d · T_0` with `g > 0`, full coverage, `d ≥ 7`.

**Theorem 5.** The gate passes iff `g · 100 ≥ θ · SHARE`. The mean test
`π ≥ θ` is independent of `d`, with

    π(g) = 100 · ( 7 / Σ_{k=1}^{7} (1 + g)^{−k}  −  1 ),

which is increasing in `g`. Hence, if both hold on one day they hold on every
day: the ramp alerts daily.

*Proof.* The sequence is increasing, so the peak over the two prior days is
yesterday, `P = T_{d−1}`, and `(T_d − P) / P = g`. For the mean,
`A = (1/7) Σ_{k=1}^{7} T_{d−k} = T_d · (1/7) Σ (1 + g)^{−k}`, so
`T_d / A` depends on `g` only. Monotonicity: each `(1 + g)^{−k}` decreases
in `g`. ∎

**Why `SHARE = 1/3` and not 1.** With `SHARE = 1` the gate demands
`g · 100 ≥ θ`: the *daily* growth must exceed the whole dial.

| dial `θ` | `g` | `π(g)` | gate at `SHARE = 1` | gate at `SHARE = 1/3` | 20 days |
|---|---|---|---|---|---|
| 15 % | +14 %/day | +63 % | `14 < 15` → quiet forever | `14 ≥ 5` → alerts daily | ×13.7 |
| 30 % | +29 %/day | +144 % | `29 < 30` → quiet forever | `29 ≥ 10` → alerts daily | ×163 |

At `SHARE = 1`, $10 a day grows to $1 629 a day in 20 days with zero alerts,
while `π` sits above 140 % every morning. At `SHARE = 1/3`, every ramp above
about `θ / 3` a day keeps alerting. Slower creep is `percent_increase`'s job,
week against week, not this rule's.

---

## 6. One dip does not re-open the same plateau

Setting: level `a`, step to `b > a` on day `s` (alerted, Theorem 4), a dip to
`b(1 − δ)` on day `s + 1` with `0 < δ < 1`, back to `b` on day `s + 2`.

**Theorem 6.** With `K = 2`, day `s + 2` is quiet. With `K = 1` it can
fire, reporting the same step a second time.

*Proof.* On day `s + 2`, `T = b`. With `K = 2`, `P = max(b(1 − δ), b) = b`
and the gate reads `0 < θ · SHARE`: quiet. With `K = 1`,
`P = b(1 − δ)` and the gate reads `δ / (1 − δ) · 100`, which is
`≥ θ · SHARE` whenever `δ ≥ θ / (300 + θ)`; the mean is still depressed by
the five days at `a`, so `π ≥ θ` typically holds as well. ∎

Example, `a = 100`, `b = 150`, `θ = 30 %`, `δ = 13 %`:

| day | `T` | `A` | `π` | `P` (`K=2`) | gate | verdict |
|---|---|---|---|---|---|---|
| `s` | 150.0 | 100.0 | +50.0 % | 100.0 | +50.0 % ≥ 10 % | **fires** |
| `s+1` | 130.5 | 107.1 | +21.8 % | 150.0 | −13 % | quiet |
| `s+2` | 150.0 | 111.5 | +34.5 % | 150.0 | 0 % < 10 % | quiet |

With `K = 1` the last row has `P = 130.5` and a gate of `+14.9 % ≥ 10 %`: a
second alert for a step reported two days earlier. The price of `K = 2`: a
return to a level seen in the last two days counts as the same event. A new
rise to that level is hidden for at most two days.

---

## 6a. A weekend is not a dip: the Monday alert

Setting: weekdays cost `w > 0`, weekend days cost `ρ w` with `0 ≤ ρ < 1`,
and every day has rows. Judge a Monday.

**Theorem 6a.** `daily_anomaly(θ)` fires on every such Monday iff

    ρ ≤ ( 7 / (1 + θ/100) − 5 ) / 2.

*Proof.* The 7 days before Monday are five weekdays and two weekend days, so
`c = 7`, `A = (5 + 2ρ) w / 7`, and with `t = θ / 100` the mean test
`T / A ≥ 1 + t` reads `7 / (5 + 2ρ) ≥ 1 + t`, which is the bound. The two
days in the peak are Saturday and Sunday, so `P = ρ w`. If `ρ = 0` then
`P ≤ 0` and the gate passes. Otherwise the bound gives
`ρ ≤ (2 − 5t) / (2(1 + t))` and `1 − ρ ≥ 7t / (2(1 + t))`, so
`(T − P) / P = (1 − ρ) / ρ ≥ 7t / (2 − 5t) > t / 3`. The gate passes
whenever the mean test does. ∎

| dial `θ` | Monday fires while the weekend day costs at most |
|---|---|
| 30 % | 19.2 % of a weekday |
| 15 % | 54.3 % |
| 5 % | 83.3 % |

`K = 2` is exactly the length of a weekend, so the peak holds no weekday to
compare with. A weekend with no rows at all is a gap, not a low day: then
`c = 5`, `A = w`, and Monday is quiet.

---

## 7. Dividing a week with gaps by 7 manufactures alerts

Setting: `c` of the 7 baseline days have data, `5 ≤ c ≤ 7`. Let `A = S₇ / c`
be the specified mean and `Â = S₇ / 7` the mean over a fixed divisor.

**Theorem 7.** `Â = (c / 7) · A`, and the percentage computed against `Â` is

    π̂ = (7 / c) · (100 + π) − 100  ≥  π,

with equality iff `c = 7` (for `T > 0`).

*Proof.* Substitute `Â` into `(T − Â) / Â · 100` and use `T / A = 1 + π/100`.
Since `7 / c ≥ 1`, `π̂ ≥ π`. ∎

On flat spend (`π = 0`) with two missing days (`c = 5`), `π̂ = 40 %`. A
false alert at the default 30 % dial, caused by nothing but the gap. A day
with no rows is a gap, not a $0 day. Below `c = 5` the rule does not judge at
all. Even the right mean rests on too little.

---

## 8. Money that is not spend reads as a spike on flat spend

Setting for `hourly_spike`: flat spend `r > 0` every hour.

**Theorem 8a (tax lump).** Suppose the month's VAT is booked as one row of
`v · 720 · r` at 00:00 on the 1st (`v` the VAT rate, 720 hours in a month)
and NOT excluded from the detection sums. Then at that hour

    m = (r + 720·v·r) / r ≥ 720 · v,

which is `≈ 166×` at `v = 23 %`. The rule fires on every 1st of the month on
spend that never changed.

**Theorem 8b (daily credit lump).** Suppose the account is fully credited:
each day's credit is booked as one row of `−24 r` at 00:00, and credits are
NOT excluded. Then for any judged hour `h`, the trailing 24-hour window
contains exactly one credit row and 24 usage rows, so `S_h = 0` and the hour
is skipped. With a per-row rounding residue `0 < ε < 12 r`, `S_h = ε` and
`A_h = ε / 24`. An ordinary hour, not 00:00, has `Y_h = r > 2 A_h`, so the
bar is the ceiling `B_h = 2 A_h = ε / 12`, and the hour reads `m = 12 r / ε`,
unbounded as `ε → 0`. Against the plain average it would read `24 r / ε`.

*Proofs.* Direct computation. ∎

Seen in production before the exclusion: on a fully credited account, a flat
hour of a few cents read as over a thousand times its baseline, and false
alerts came about twice a day. This is why `X_detect = {Tax, Credit, Refund}`, and
why the rule for the set is *leave out a type when the money is not spend*.
AWS books it as a lump at a coarser grain than the rule judges. The
bill-facing rules keep every type. Tax and credits are the invoice.

---

## 9. A flat recurring lump alerts once

Setting: flat spend `r > 0` per hour, except that the hour `τ` costs
`L > r` every day (a nightly backup, a once-a-day storage charge). Judge
hour `τ` on a day whose yesterday also carried the lump.

**Theorem 9.** `S = 23 r + L`, `A = (23 r + L) / 24`, `Y = L`, and

    m = L / min(L, 2A) = max( 1, L / (2A) ).

Hence the echo fires iff `L ≥ 2 θ A`, i.e. (for `1 < θ < 12`) iff

    L ≥ 23 θ r / (12 − θ).

The **first** occurrence, whose yesterday at `τ` was an ordinary hour, has
`A = r`, `B = r`, `m = L / r`, and fires iff `L ≥ θ r`.

*Proof.* `L > r ⟹ L > A` (since `24 L > 23 r + L ⟺ L > r`), so
`min(L, 2A) ≥ A` and the outer `max` is inert. Then `m = L / min(L, 2A)`.
If `L ≤ 2A`, `m = 1 < θ`. If `L > 2A`, `m = L / (2A)`. Solve `L ≥ 2θA`
for `L`. ∎

At `θ ≥ 12` the echo never fires: `L / (2A) = 12 L / (23 r + L) < 12`. This
is why `θ > 1`: at `θ = 1` every echo would pass `m ≥ θ`, since `m ≥ 1`
always. Only the dollar minimum holds back an echo at `L ≤ 2A`, where
`x − B = 0`.

At the default `θ = 3`:

| lump `L` (in units of `r`) | first day | every later day | before the term existed (`B = A`) |
|---|---|---|---|
| `L < 3 r` | quiet | quiet | quiet |
| `3 r ≤ L < 3.29 r` | **fires** | quiet | same: fires once, then quiet |
| `3.29 r ≤ L < 7.67 r` | **fires** | quiet | **fires every day forever** |
| `L ≥ 7.67 r` | fires | fires | fires |

(Before the term: `m = L / A = 24 L / (23 r + L) ≥ θ ⟺ L ≥ 23 θ r / (24 − θ)`,
which is `3.29 r` at `θ = 3`.) Rows 1, 2 and 4 are the same under both
rules. The term changes only row 3, and that row is the point. The first lump
is news. The three hundred identical echoes are not. The last row is the known
cost, stated in §10.

---

## 10. The floor guarantee — a recurring hour cannot hide unbounded growth

**Theorem 10.** For every judged hour, `B_h ≤ LIFT · A_h`. Hence any hour
with `x_h ≥ LIFT · θ · A_h` and `x_h − B_h ≥ MIN_OVER_USD` fires, whatever
`Y_h` is.

*Proof.* `B_h = max(A_h, min(Y_h, LIFT·A_h))`. Both arguments of the max are
`≤ LIFT · A_h` (the first because `LIFT ≥ 1`). So
`m_h = x_h / B_h ≥ x_h / (LIFT · A_h) ≥ θ`. ∎

At the shipped defaults that is **6× the day's average hour**.

**Why the clamp is not optional.** Without it, `B = max(A, Y)`, the bar
follows yesterday without limit, and a recurring charge that *doubles* can
stay quiet. Take an account at $1 000 a day, so `r ≈ $41.67` an hour. A
nightly job costs $150 on day 1 and fires: `150 / 41.67 = 3.6×`. On day 2 it
costs $300:

| day 2, hour `τ` | |
|---|---|
| trailing 24h average `A` | $46.18 |
| yesterday, same hour `Y` | $150.00 |
| ceiling `LIFT · A` | $92.36 |
| **clamped** `B = max(A, min(Y, 2A))` | $92.36 → `m = 3.25×`, **fires** |
| unclamped `max(A, Y)` | $150.00 → `m = 2.0×`, quiet |
| `daily_anomaly` that day | +23.9 % against a 30 % dial: quiet |

That is $4 500 a month of new spend, and without the clamp nothing in the
default rule set would have caught it.

**The mirror-image cost.** By Theorem 9, a *flat* recurring lump above
`LIFT · θ · A` re-fires daily. The clamp buys the floor guarantee by giving
back the top of the range. What this rule cannot see is same-hour growth that
is under `θ×` day over day *and* under the ceiling.

**Why `LIFT = 2`.** A real day swings about ±30 % around its mean. Past 2×,
"yesterday" is not time of day any more. It is a lump, and a lump should not
get to hide growth.

---

## 11. The day-over-day term never creates an alert

**Theorem 11a (one-off spikes are unchanged).** If `Y_h ≤ A_h` then
`B_h = A_h`.

*Proof.* `Y_h ≤ A_h ≤ LIFT · A_h`, so `min(Y_h, LIFT·A_h) = Y_h` and
`max(A_h, Y_h) = A_h`. ∎

So when yesterday was ordinary, the rule is bit for bit the plain "hour
against the trailing average" test.

**Theorem 11b (monotone in the safe direction).** `B_h ≥ A_h` always. For
`x_h ≥ 0`, `m_h ≤ x_h / A_h`: an hour quiet against the plain average is
quiet against `B_h`. For `x_h < 0`, `m_h < 0 < 1 ≤ θ`: a credited hour never
fires under either baseline.

*Proof.* The outer `max`. ∎

Together: **no value of `Y_h` can turn a quiet hour into an alert.** The term
can only silence. Theorem 10 bounds how much.

---

## 12. The judged hour is the worst multiple, not the most dollars

Within one scan the six judged hours have *different* bars. One hour's
yesterday may be a lump, the next hour's an ordinary hour. So ranking the
breaching hours by dollars and by multiple gives different answers. The spec
ranks by multiple, because the multiple is what the rule tests. The judged
hour is also the deduplication key, so the same hour never alerts twice, and
the anchor for "which service drove it". Ties go to the more recent hour.

Before the day-over-day term, neighbouring hours had near-identical bars and
the two orders agreed almost always. A swapped comparison passed the whole
suite and was caught in review. A named test pins it now.

---

## 13. Boundaries: "exactly at the limit" alerts

Every firing comparison is `≥`. On the line `value = θ` the verdict is
"fire". For verification this matters in one way. Boundary cases are tested
at **dyadic** thresholds, multiples of 1/4, 1/8 and so on, where binary
floating point and exact rationals agree bit for bit. There the engine's
float comparison and the oracle's exact comparison ask the same question, and
the test pins the operator, `≥` against `>`.

That does not carry over to real data. When the threshold or the inputs are
not dyadic, the float value can land a hair below the exact one:
`(1.15 − 1) / 1 · 100` is `14.999999999999991` in binary, while the exact `π`
is `15`. Cents are not dyadic either: `(0.30 − 0.20) / 0.20 · 100` is
`49.999999999999986`, while the exact `π` is `50`, a dyadic threshold. Exactly
on the line, or within rounding error of it, a float comparison can stay
quiet where the exact one fires. Away from the line, by more than rounding
error, both agree.

---

## 14. The verification argument, and its limits

The production engine computes the same functions over SQL sums in floating
point. We do not prove the source formally. We test it against the oracle in
this repository, and here is the argument for why that suffices:

1. **Factoring.** Each rule is `decision ∘ aggregation`. Aggregation (`N`,
   `N⁻`, `C`, `H`, `d*`) is tested against a real database on engineered rows:
   half-open edges, distinct-day counting, granularity restriction, the
   record-type exclusions, the hourly day-minus-one anchor.
2. **Piecewise rationality.** Within each branch cell every reported value is
   a ratio of affine functions of the input sums (`T − θ`, `(T − A)/A · 100`,
   `M / c · DIM`, `x / (S/24)`), and the firing predicate is one inequality
   between such functions.
3. **Point coverage.** For every cell the tests place interior points, the
   bounding hyperplane itself (`=` cases), and its ±ε neighbours, at several
   scales. In exact arithmetic, two implementations whose values are ratios
   of affine functions of the sums, *with the same branch structure*, and
   that agree on enough such points compute the same function on the whole
   cell. For the production engine, that form is an assumption about code
   you cannot see. The tests check it only at the points they place. The engine runs
   in floating point, so the argument holds up to rounding, and §13 shows
   where rounding can matter.
4. **Branch structure is pinned separately.** A *different* branch structure
   is caught, when it differs on a cell we test, either by the partition
   cases (each cell has a witness) or by a
   strict data store that answers only the window queries the specification
   defines and raises on anything else. This pins more than arithmetic: the
   30-day fallback must be lazy (a fallback read under a healthy baseline
   fails), a skip must short-circuit before reading sums, and a window
   shifted by one hour dies with "off-spec window queried".
5. **Exactness.** Datasets are built from dyadic rationals with
   divisor-aligned sums, so every intermediate in both arithmetic systems is
   exact and every expected value is a hand-checkable literal. No tolerance
   does any work; every historical defect was ≥ $0.01.
6. **Falsification.** Each historical defect is periodically re-introduced
   into the engine and the suite must fail *in the test written for that
   defect* (`FIELD_NOTES.md`).

**Limits.** This is a testing argument, not a proof of the source. It is
not a Coq or TLA+ proof. A branch that exists only on a region no test
touches is not caught. Floating point is handled by choosing exact test
data, not by proving the float code. It does not cover ingestion, that AWS's
numbers were written down faithfully. It does not cover delivery, that a
provider sent what we handed it. It does not cover the policy around the
rules: cooldowns, deduplication, caps. Those have their own tests.
`hourly_spike` sees six hours back, by design. The proof pins that horizon
rather than pretend it away.
