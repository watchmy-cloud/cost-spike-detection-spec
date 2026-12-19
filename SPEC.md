# The five rules

Every spend alert we send is one of the five tests below coming out true on one
account's cost history. This file defines the input, the sums the rules read,
and each rule. `PROOFS.md` proves what they guarantee. `reference/oracle.py`
is this text as code.

Notation. `[s, e)` is a window that includes `s` and stops before `e`. Money
is a rational number. `⊥` means "no data". `θ` is the rule's threshold. You set
it, or the sensitivity dial sets it for you.

## 1. Input model

An account's history is a finite set of rows

    (t, g, r, a, svc)

- `t` — a timestamp, the start of the period the row covers
- `g ∈ {hourly, daily}` — the granularity the row was published at
- `r` — the record type Cost Explorer gives the row: `Usage`, `Credit`,
  `Tax`, `Refund`, `Fee`, or whatever else it emits. There is no closed list,
  on purpose.
- `a` — the amount in USD, signed (credits and refunds are negative)
- `svc` — the AWS service the row is for. One service matters to the rules:
  `AWS Cost Explorer`, the fee AWS charges for each call we make.

The rules read the whole history, not a window of it. The read rule (below)
looks at where hourly history begins and ends, and at every row of a day.

Rows come from Cost Explorer's unblended cost, split by service and record
type. Hourly rows exist only where
the account has hourly data switched on. Daily rows cover the rest. An
account can hold both kinds.

**The read rule: one granularity per day.** One day can hold both kinds.
Then the day must not count twice. Hourly history has two edges: the day of
its first row and the day of its newest row. Those two days are usually
partial. Let `W` be the edge days that also hold a non-Tax daily row. Every
daily-grain sum in §2 then reads:

- on a day in `W`, the daily row: the day's non-Tax hourly rows are left out;
- on any other day, the hourly rows: a non-Tax daily row is left out when
  its day holds a non-Tax hourly row. A day with daily rows only reads them.

Tax is never left out. Each day's Tax row is stored once, at the granularity
of that day's other rows, and the rules assume that: two Tax rows on one day
would both count.

Edges are the two ends of the whole hourly history, not of each run of it.
Two known limits follow:

- Hourly data that stops and starts again leaves partial days inside the
  history. Such a day reads its partial hours, and reads low. So does the
  day hourly data stopped, once it comes back, even if that day has a daily
  row.
- Any non-Tax daily row puts an edge day in `W`, even a day's credit alone.
  The day then reads the credit, and the usage in its hourly rows is lost.

## 2. The sums

Two record-type sets:

    X_detect = {Tax, Credit, Refund}     the types the baseline-judging rules ignore
    X_anchor = {Tax}                     the types that never anchor "newest data"

Define, over the rows of one account:

| Symbol | Definition | Meaning |
|---|---|---|
| `N(s, e)` | `Σ a` over rows with `s ≤ t < e` | the NET bill in the window, every type |
| `N⁻(s, e)` | `Σ a` over rows with `s ≤ t < e`, `r ∉ X_detect` and `svc ≠ AWS Cost Explorer` | the SPEND in the window, without money that is not spend |
| `N⁻_hourly(s, e)` | the same over hourly rows, read as stored | what `hourly_spike` reads |
| `C(s, e)`, `C⁻(s, e)` | number of distinct calendar days in `[s, e)` with ≥ 1 row that `N`, or `N⁻`, reads | coverage: how many days we actually have data for |
| `H` | `max t` over hourly rows with `r ∉ X_anchor`, else `⊥` | newest hourly data |
| `F` | `min t` over hourly rows with `r ∉ X_anchor`, else `⊥` | where hourly history begins |
| `D` | `max t` over daily rows with `r ∉ X_anchor`, else `⊥` | newest daily data |
| `α` | see below | the anchor: which kind of data detection follows |
| `d*` | `day(H) − 1` if `α = hourly`; `min(day(D), today − 1)` if `α = daily`; `⊥` if `α = ⊥` | the latest COMPLETE day |

`N`, `N⁻`, `C` and `C⁻` read the rows the read rule of §1 keeps.
`N⁻_hourly` does not apply it: on an edge day in `W` the hourly rows still
count there. `H`, `F` and `D` look at every service.

On the daily anchor, the last hourly day is partial. When it holds no
non-Tax daily row, the daily rules (§4.1, §4.2, §4.4) leave all its hourly
rows out of their sums and their coverage. All means all: an hourly Tax row
on that day goes too. That is the one exception to "Tax is never left out".

The anchor depends on `now`, the time of the check. "Today" and "the current
month" in the rules below are `day(now)` and its month.

    α = ⊥         if H = ⊥ and D = ⊥
        daily     if H = ⊥
        daily     if D ≠ ⊥, day(D) > day(H), and now − H > 72 h
        hourly    otherwise

Hourly data is preferred. Detection moves to daily data only when hourly
data has gone stale, more than 72 hours old, and daily data has moved on to
a later day. Both must hold.

Notes on these definitions.

**Why `X_detect`.** AWS books some money as one lump, at a coarser grain than
the rule judges. The month's tax is one row at 00:00 on the 1st. The day's
credits are one row per service at 00:00. On flat spend, such a row reads as
a spike. With the sign flipped, it eats the baseline, and then every ordinary
hour reads as a spike. The rule for the set: *leave out a record type when the
money is not spend*. The two bill-facing rules, `daily_threshold` and
`absolute_cap`, keep `N`. Tax and credits are the invoice.

The set is a list, and anything not on it counts as spend. A record type we
have not met, such as a monthly fee, a Savings Plans row or a discount, is
read as spend. A fee booked on the 1st would read as a spike that day and
lift the week's mean after it. `absolute_cap` would project it across the
month: $500 on the 1st and $10 a day read as $5,300 on the 4th. A negative
row, such as a Savings Plans negation or a discount, works the other way: it
eats the baseline, as a credit does (`PROOFS.md` §8b). That is a known
limit.

**Why the fee is not spend.** Each call we make to Cost Explorer costs a
cent. It is on your bill, so `N` keeps it. It is our cost of watching, not
your spend, so detection leaves it out.

**Why `d*` steps back a day under hourly data.** Cost Explorer publishes
hourly rows hours late. The newest hourly day is always a partial day, so we
never judge it as a whole one. A daily row is taken as a whole published
day, except today's, which is still filling in. Today gets its own check
(§4.6).

**Why Tax never anchors.** The tax row is stamped at the start of the month,
often before the usage it taxes has landed. Letting it set `H` or `D` once
made a partial day look complete.

**Why the anchor can move.** Hourly data can stop while daily data goes on:
hourly data switched off, or a fetch failing. If `d*` followed `H` for good,
the daily rules would judge the same old day forever, and a real spike in
the daily data would never alert. After 72 hours of silence the hourly data
is stale, and detection follows the daily data. Until then `d*` stays on
the last hourly day, so a spike in the daily data waits up to 72 hours. We
are told when we notice hourly data has stopped. You are not. That is a
known limit.

After the switch, the last hourly day is partial. The daily rules leave it
out, as above. `percent_increase` stays quiet while its windows still reach
it (§4.3), for up to two windows. That is a known limit.

**Any service sets newest data.** `H` and `D` count every service, the
Cost Explorer fee included. A fee row stamped later than the usage moves `H`
ahead of it, and `d*` with it, to a day whose usage has not all landed. That
day reads low. `F` counts every service too, and every record type but
Tax. On a new account, a fee or a credit row hours before the first usage
starts `hourly_spike`'s 24 hours early. The hours between read as $0, and
flat spend can trip it. `percent_increase` uses `E` instead (§4.3). That is
a known limit.

**Why coverage follows the rule's own sum.** A day counts as covered only
if it holds a row that the rule adds up. A day with only a Tax row, such as
the VAT row on the 1st, is covered for `absolute_cap`, which reads `N`, and
not for `daily_anomaly`, which reads `N⁻`.

## 3. Constants

| Constant | Value | Used by |
|---|---|---|
| `MIN_BASELINE_DAYS` | 5 | `daily_anomaly` — minimum covered days out of 7 |
| `K` | 2 | `daily_anomaly` — how many recent days form the peak |
| `SHARE` | 1/3 | `daily_anomaly` — the share of θ the "still rising" gate demands |
| `MIN_PROJECTION_DAYS` | 3 | `absolute_cap` — minimum days before projecting |
| `HOURLY_STALE_HOURS` | 72 | the anchor `α` — how old hourly data may get before detection follows daily data |
| `SCAN_HOURS` | 6 | `hourly_spike` — how many newest hours are judged |
| `BASELINE_HOURS` | 24 | `hourly_spike` — trailing window for the average hour |
| `DOD_OFFSET` | 24 h | `hourly_spike` — "the same hour yesterday" |
| `LIFT` | 2 | `hourly_spike` — how far yesterday may raise the bar, in multiples of the average |
| `MIN_OVER_USD` | $0.50 | `daily_anomaly`, `percent_increase`, `hourly_spike` — the least a judged window must run over its baseline, in dollars |

`DOD_OFFSET` equals `BASELINE_HOURS` today. It is a separate constant on
purpose. One answers "how long a window do we average". The other answers
"what does yesterday mean". Widening the average must not move the comparison
to another time of day.

`MIN_OVER_USD` is the dollar minimum of the three relative rules. On an
account that spends cents, a percentage means nothing: doubling a $0.003
day is +100 %. A relative rule fires only when the judged window
also ran at least $0.50 over its baseline. The two dollar rules have no
minimum: their threshold is already a dollar line the user drew.

Every firing comparison is `≥`. A value exactly at the limit alerts.

## 4. The rules

### 4.1 `daily_threshold(θ $)` — "yesterday cost more than θ"

Quiet if `d* = ⊥`. Otherwise, with

    T = N(d*, d* + 1 day)

**fire ⟺ T ≥ θ.** Report `T` and `T − θ`.

On the daily anchor today also gets the same-day check (§4.6).

### 4.2 `daily_anomaly(θ %)` — "yesterday was θ% above its own week, and is still rising"

Quiet if `d* = ⊥` or `C⁻(d* − 7d, d*) < MIN_BASELINE_DAYS`.

Baseline, with `c = C⁻(d* − 7d, d*)`:

    A = N⁻(d* − 7d, d*) / c            if positive,
        else N⁻(d* − 30d, d*) / 30     if positive,
        else quiet.

The 30-day sum is read only when the 7-day mean is not positive. That
laziness is part of the spec (`PROOFS.md` §14).

The fallback divides by 30, not by the days that have data. That is not
consistent with the 7-day mean, which divides by `c` for the reason Theorem 7
gives. It is how the rule works today. A 30-day window with gaps reads low,
so `π` reads high. The fallback only runs when the 7-day sum of `N⁻` is zero
or below.

Judged day and change against the mean:

    T = N⁻(d*, d* + 1d)
    π = (T − A) / A · 100

Recent peak, over the `K` days just before the judged one:

    P = max { N⁻(d* − k·1d, d* − (k−1)·1d) : k = 1 … K }

**fire ⟺ π ≥ θ ∧ ( P ≤ 0 ∨ (T − P)/P · 100 ≥ θ · SHARE ) ∧ T − A ≥ MIN_OVER_USD.**

Report `π` and `T − A`, both against the plain mean.

Why each piece is there.

- *Dividing by `c`, not 7, and the floor of 5.* A day with no rows is a gap,
  not a $0 day. Divide a week with gaps by 7 and the mean drops, so `π` rises
  (Theorem 7). Below 5 covered days we do not judge at all.
- *The second gate.* A step change lifts the 7-day mean for a whole week. The
  mean alone re-fires every morning on spend that stopped moving. The judged
  day must also beat the days just behind it (Theorem 4).
- *A third of θ, not θ.* At the full dial the gate hides a compounding
  runaway. +14 % a day under a 15 % dial never clears it, and the bill nearly
  doubles in five days. At a third, every ramp above about θ/3 a day keeps alerting
  (Theorem 5). Slower creep is `percent_increase`'s job.
- *A two-day peak, not yesterday.* One dip, from a day of credits or a
  missed fetch, must not make the return to a plateau we already reported
  look like news (Theorem 6). `P ≤ 0` means there is nothing to compare
  against, so the gate passes.
- *What the two-day peak does not cover: a weekend.* A weekend is two low
  days, so on Monday both days in the peak are low and the gate passes. An
  account that spends less on weekends gets an alert every Monday when the
  weekend day costs at most `(7 / (1 + θ/100) − 5) / 2` of a weekday: 19 %
  at θ = 30 %, 54 % at 15 %, 83 % at 5 % (Theorem 6a). A step change just
  before a weekend can alert twice: on the day it happens, and again on
  Monday.

### 4.3 `percent_increase(θ %, W hours)` — "the last W hours cost θ% more than the W before"

Anchor:

    A = H + 1h                       if α = hourly
    A = min(D + 24h, today 00:00),
        W ← 24·max(⌈W/24⌉, 1)        if α = daily      (daily rows sit at midnight)
    quiet                            if α = ⊥

On the daily anchor, quiet while the windows still reach the last hourly day:
if `H ≠ ⊥` and `day(H) ≥ day(A − 2W)`. That day is partial, and judging it
against whole daily days is not a fair comparison.

Quiet, too, until the history reaches the earlier window: if `E = ⊥` or
`E > A − 2W`, where `E` is the oldest row `N⁻` counts. That is the read
rule applied, without Tax, Credit, Refund and the Cost Explorer fee. On the
hourly anchor only hourly rows count, so a day read from its daily row does
not start the history. On the daily anchor any row counts, except the hourly
rows of `day(H)`. A new account has one day, or one hour, against a full
window. Flat spend would read as a rise of hundreds of percent. A credit or
a fee is not spend history, so it does not start it.

An account with a long daily history that starts getting hourly data waits
`2W` of hourly data, and a day more when its first hourly day has a daily
row. That is a known limit, and it errs quiet.

With

    Cur  = N⁻(A − W,  A)
    Prev = N⁻(A − 2W, A − W)

quiet if `Prev ≤ 0`; else

    π = (Cur − Prev) / Prev · 100

**fire ⟺ π ≥ θ ∧ Cur − Prev ≥ MIN_OVER_USD.** Report `π`, `Cur − Prev`, and the effective `W`.

On the daily anchor, `W` is rounded up to whole days: 6 becomes 24, 36
becomes 48. A part-day window would put one daily row in `Cur` and two in
`Prev`, and flat spend would read −50 %. Whole days compare like with like.
The rounded `W` is the one reported. On the hourly anchor, `W` is used as
given.

`percent_increase` has no coverage check. A missing day in `Prev` reads as
$0: with two of seven days missing, flat spend reads +40 %. That is a known
limit.

`Prev ≤ 0` is quiet because a credited window nets to zero or below. Divide
by that and a real spike changes sign (Theorem 2).

### 4.4 `absolute_cap(θ $)` — "this month is on track to pass θ"

Quiet if `d* = ⊥` or `d*` lies before the first day of the current month.
With

    M   = N(month_start, d* + 1d)          month to date, every record type
    c   = C(month_start, d* + 1d)
    DIM = days in the current month

- if `c ≥ MIN_PROJECTION_DAYS`: `P = M / c · DIM`; **fire ⟺ P ≥ θ**; report `P` ("on track for")
- if `c < MIN_PROJECTION_DAYS`: no projection. One day times 31 is a guess.
  But **fire ⟺ M ≥ θ**, reporting `M`. Spend already past the cap is a fact,
  not a forecast.

Theorem 3 shows why the projection, not the month to date, must be both the
trigger and the number once `c ≥ 3`.

On the daily anchor today also gets the same-day check (§4.6).

### 4.5 `hourly_spike(θ ×)` — "one hour cost θ times its baseline"

Quiet unless `α = hourly`. On the daily anchor the hourly data is stale, and
judging it again would repeat an old alert. For each of the `SCAN_HOURS`
newest hours
`h ∈ {H, H − 1h, …, H − 5h}`:

1. skip if `F > h − BASELINE_HOURS`: hourly history does not cover the whole
   baseline window. A fresh account's six hours divided by 24 read a quarter
   of the truth, and a flat hour fired;
2. skip if `S_h = N⁻_hourly(h − 24h, h) ≤ 0`. A missing hour counts as
   $0: no row is stored for an hour without cost, so a gap in the data and a
   free hour look the same. After a gap of many hours, `S_h` reads low and a
   flat hour can fire. That is a known limit;
3. otherwise, with

       A_h = S_h / 24                              the average hour of the trailing day
       Y_h = N⁻_hourly(h − 24h, h − 23h)           the same clock hour yesterday
       B_h = max( A_h, min( Y_h, LIFT · A_h ) )    yesterday CLAMPED into [A_h, LIFT·A_h]
       x_h = N⁻_hourly(h, h + 1h)                  the judged hour
       m_h = x_h / B_h

**fire ⟺ any `m_h ≥ θ` with `x_h − B_h ≥ MIN_OVER_USD`.** The judged hour is
the one among those with the highest `m_h`; ties go to the more recent hour.
The dollar minimum is checked per hour, so an hour of cents at a large
multiple can never be the judged hour and hide a real one. Report `m`, `x_h`, `B_h`, and `x_h − B_h`.

Why `B_h` looks like that.

- *Yesterday, `Y_h`.* AWS books some charges as one hourly row a day. Database
  backup storage lands at 23:00 UTC. Object storage bills its "timed storage"
  once a day. Such an hour is about 24 times its own share of a flat `A_h`.
  Against the average alone it breaches every day, forever, on a cost that
  never moved. So the hour must beat both the day around it and its own
  yesterday. The first lump alerts. The identical echoes do not (Theorem 9).
- *The ceiling, `LIFT · A_h`.* Without it the bar follows yesterday without
  limit. A recurring hour could then hide any same-hour growth under θ×,
  forever. With it the rule keeps one promise that fits on a line:

  > **Floor guarantee.** Any hour the rule judges (not skipped in steps 1
  > and 2) that costs `≥ LIFT · θ · A_h`, and runs `MIN_OVER_USD` over its
  > bar, alerts, whatever yesterday looked like. At the shipped defaults, 6 times the day's average
  > hour.

  (Theorem 10.) `LIFT = 2` because a real day swings about ±30 % around its
  mean. Past 2×, "yesterday" is not time of day any more. It is a lump, and a
  lump should not get to hide growth.
- *The floor, `A_h`.* When yesterday was ordinary (`Y_h ≤ A_h`) the bar is
  the plain average. A one-off spike is judged exactly as it was before the
  term existed (Theorem 11). A missing (`0`) or credited (negative) `Y_h`
  lands in the same place with no special case.

### 4.6 Today on daily data, and one alert per day

On the daily anchor, `d*` is never today, because today's row is still
filling in. A spike that already broke a dollar limit should not wait for
tomorrow. So `daily_threshold` and `absolute_cap` also look at today, when
`α = daily` and `day(D) = today`. They look only at money already spent:

- `daily_threshold`: **fire ⟺ N(today, today + 1d) ≥ θ.** Report it and its
  excess.
- `absolute_cap`: **fire ⟺ M' = N(month_start, today + 1d) ≥ θ.** No
  projection and no coverage minimum. Report `M'`.

The judged day of such an alert is today. These sums follow §2: on the
daily anchor, the last hourly day without a daily row is left out.

`daily_threshold`, `daily_anomaly` and `absolute_cap` alert at most once
per account and judged day. This one piece of deduplication is in the spec,
because it decides which day gets judged. The rest, for the other two rules
too, is policy outside it. A rule judges
`d*` first, unless it has already alerted on `d*`. If `d*` breaches, that is
the alert. Otherwise it runs the same-day check, unless it has already
alerted on today. After midnight, today becomes `d*`. If it already alerted
as today, it is not judged again.

The same-day cap alert uses the cap's message, which says "on track for".
Here the number is money already spent. That is a known limit.

## 5. Shipped defaults

You pick a sensitivity from 1 (relaxed) to 5 (strict). It sets the two
rules every new account starts with:

| Position | `daily_anomaly` θ | `hourly_spike` θ |
|---|---|---|
| 1 | 100 % | 10× |
| 2 | 60 % | 6× |
| 3 (default) | 30 % | 3× |
| 4 | 15 % | 2× |
| 5 | 5 % | 1.5× |

Position 1 also adds an `absolute_cap` of $1 000 as a safety net.
`daily_threshold`, `percent_increase` and other caps you add by hand. The
shape of each rule is what this file commits to. The defaults are product
choices and may move.

## 6. Reporting precision

Every dollar figure we report is rounded to cents, half up. Differences are
taken on exact decimals first and rounded after, never on binary floats
(`FIELD_NOTES.md`, "The one-cent defect"). The yes/no tests compare unrounded
values.
