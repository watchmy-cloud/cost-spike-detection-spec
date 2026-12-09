# Field notes

Every rule in `SPEC.md` has a scar behind it. These are the scars.

Each one is a named test now. From time to time we put the defect back into
the production engine, and the suite has to fail in that exact test. No
customer can be identified here.

## The missing two days (`PROOFS.md` §7)

Two days of cost data went missing. The 7-day baseline had five days of
data in it. The rule divided the week's spend by 7 anyway. The mean dropped by
two sevenths, and the next morning every flat account reported +40 %.

Fix: divide by the days that have data, and refuse to judge below 5 of 7. A
gap is not a $0 day.

## Right verdict, wrong number (`PROOFS.md` §3)

A change to `absolute_cap` returned as soon as the month to date crossed the
cap. The alert was right to fire. The number it quoted was wrong: $1 100, the
month so far, instead of $1 650, the month on track.

This is why the check is on every number, not only on yes or no.

## The tax row (`PROOFS.md` §8a)

AWS books the whole month's tax as one row, stamped 00:00 on the 1st, and
rewrites it in place all month. At hourly grain that row is a whole month's
VAT landing in one hour: about a fifth of the month's spend, at
your country's rate. On the 1st, every account "spiked".

Tax left the detection sums. It stays in the bill-facing rules, because tax is
on the invoice.

The same row taught a second lesson. It is stamped at the start of the month,
often before the usage it taxes exists. Once, it set "newest data" and made a
partial day look complete. Tax no longer anchors anything.

## The credited account (`PROOFS.md` §8b)

An account ran on AWS credits. The day's credit is one row per service at
00:00. Every 24-hour net baseline on that account was rounding dust near zero.
A flat hour of a few cents read as over a thousand times its baseline. The
false alerts came about twice a day.

Credits and refunds joined tax in the exclusion set. We replayed that
account's history read-only. Nearly every breaching hour went away. The one
alert left was a real increase.

## The nightly backup (`PROOFS.md` §9, §10)

A database backup-storage charge books as one hourly row at 23:00 UTC, every
day. Against a flat 24-hour average that hour is about 3.3 times the mean. The
account's 3× rule fired every night for two weeks on a cost that had not
changed.

We added yesterday to the bar. An hour must now beat the same hour one day
earlier too.

Then review found the new term had no ceiling. A recurring charge that doubled
from $150 to $300 would lift the bar with it and stay quiet. The daily rule
read that day as +23.9 % against a 30 % dial, so it would have missed it too.
The clamp to `[A, 2A]` came out of that review. So did the one-line promise in
`SPEC.md`: at the default dial, an hour the rule judges at 6 times the
day's average alerts, whatever yesterday cost.

## One email a day for one change (`PROOFS.md` §4 to §6)

An account had one step change in spend. The 7-day mean stayed high for a
week, and the account got one email every morning for a thing that happened
once.

We replayed such accounts read-only, before and after the "still rising"
gate. Spike days fell by half or more. Where they did not, it was a real
multi-day climb. An earlier draft of the gate clamped hard toward yesterday
and cut it to one day. The shipped `SHARE = 1/3` keeps it.

The first version of the gate demanded the full dial. It shipped. Review then
showed that +29 % a day under a 30 % dial would run 20 days, from $10 to
$1 629, with zero alerts. Our demo's own graded spikes stopped grading at the
same time, and that is how the test for it was found.

## The one-cent defect

A day's spend summed to exactly 431/200, that is $2.155, in the database. The
nearest binary float is 2.1549999999999998. Rounded to cents: $2.15. Correct:
$2.16. Against a $2.15 rule, the "over by" figure read $0.00 instead of $0.01.

Fix: turn each number back into an exact decimal before subtracting, then
round half up. Subtract first and the cent is gone. `2.155 − 2.15` in binary
is `0.004999999999999893`, and no rounding can see the half cent in that.

## The one the suite missed (`PROOFS.md` §12)

We swapped the judged-hour ranking from "highest multiple" to "most dollars".
The whole suite passed. Neighbouring hours had near-identical baselines, so
the two orders agreed on every dataset we had. Adding yesterday to the bar
made them differ. A reviewer caught it, not the suite. It has its own test now.

## The checker that proved nothing

The first run of our read-only check against production data reported 14
mismatches. All 14 were bugs in the checker. It probed the boundary at
infinite precision and handed the engine a float. Its read-only self-test
passed on an unrelated database error. We fixed both before drawing any
conclusion.

A verification tool deserves the same doubt as the code it verifies.
