# How watchmy.cloud detects your AWS cost anomalies

[![tests](https://github.com/watchmy-cloud/cost-spike-detection-spec/actions/workflows/tests.yml/badge.svg)](https://github.com/watchmy-cloud/cost-spike-detection-spec/actions/workflows/tests.yml)

[watchmy.cloud](https://watchmy.cloud) reads your AWS costs every hour and tells you when they jump. This repository is the mathematics behind that call. We publish it so you can check our reasoning, not take our word.

## What we can see

One read-only role, one permission: `ce:GetCostAndUsage`. That is the Cost Explorer call that returns your costs. We ask for money, split by service and by hour, and, for a breakdown, by usage type. A usage type names what you pay for, such as an instance size or gigabytes stored. We do not see what runs on it, what is in your storage, or what is in your logs. The permission would let us ask Cost Explorer for more, such as your tags. We do not ask. We cannot change anything.

The exact CloudFormation template you deploy is public at [watchmy-cloud/aws-connector](https://github.com/watchmy-cloud/aws-connector). This repository is the other half: what we do with the numbers once we have them.

## What is here

| File | What it holds |
|---|---|
| [`SPEC.md`](SPEC.md) | The input model and the five rules. Every spend alert we send is one of these five tests coming out true. |
| [`PROOFS.md`](PROOFS.md) | What the rules guarantee, with proofs. No division is ever undefined. At the default dial, an hour the rule judges at 6 times the day's average alerts, whatever yesterday cost. One step change does not alert every morning for a week. |
| [`FIELD_NOTES.md`](FIELD_NOTES.md) | The real failures that shaped each rule. The tax row. The credited account. The backup hour. Anonymised. |
| [`reference/oracle.py`](reference/oracle.py) | The rules as code, in exact rational arithmetic. No floats. No network. No database. |
| [`tests/`](tests/) | Every theorem in `PROOFS.md`, run against the oracle, and every branch of the oracle. The known limits are tests too, so they cannot change quietly. |

```
pip install -r requirements-dev.txt
python -m pytest --cov=reference --cov-branch
```

## What is not here

This is a specification, not a product. You cannot run it against an account. On purpose, it leaves out:

- reading Cost Explorer: pagination, the 12 to 48 hour lag, hourly versus daily data, backfill, rate limits, the fee AWS charges per call;
- storing the data, scheduling the checks, and retrying when something fails without double-alerting you;
- the cross-account IAM role, the OAuth integrations, and every delivery channel: email, SMS, Slack, JIRA, GitHub, webhooks;
- cooldowns, deduplication, caps, and the rest of the policy that turns "true" into one message you want to read. One exception: a daily rule alerts once per day it judges, and `SPEC.md` §4.6 states it, because it decides which day gets judged;
- the synthetic data we tune thresholds against.

The functions here are pure. Each takes a few sums over your cost history and returns yes or no, plus the numbers we quote in the message. Everything around them is the work we do so you do not have to.

## How we check production against this

The code that runs in production is a second implementation, over SQL sums, in floating point. It shares no code with the oracle here.

The tests in this repository check the arithmetic: the oracle against `PROOFS.md`. The production product has its own suite, more than two thousand tests over the whole product. That suite is private, because it is the product. You can run what is here. For what follows, you take our word, and we tell you so. That suite makes the two implementations agree on:

- every branch of every rule, taken and not taken;
- every decision boundary: the exact "equals" case and a hair to each side;
- a dense grid of thresholds and inputs;
- the same, end to end, on a real PostgreSQL database and through the whole alert pipeline, with the delivered payload checked number by number.

The argument: inside each branch, every number a rule reports is a ratio of two straight-line functions of the input sums, and the firing test is one inequality between such functions. If the production code has that same form and the same branches, then agreeing on enough points inside a branch, on its boundary, and just beside it means agreeing everywhere in that branch. That "if" is an assumption about code you cannot see. `PROOFS.md` §14 states the argument and where it stops. It is a testing argument, not a proof of the source. In floating point it holds up to rounding, and `PROOFS.md` §13 shows where rounding can bite: a value at, or within rounding error of, the threshold.

We also break the production engine on purpose. Each defect in `FIELD_NOTES.md` is re-introduced from time to time, and the suite must fail in the test written for it.

## What this does not catch

We say this here because a rule you cannot see the edge of is a rule you cannot trust.

- A charge that recurs at the same hour every day and grows slower than the dial, while staying under 6 times the day's average hour, is not a spike to the hourly rule. `PROOFS.md` §10 states the bound exactly.
- The hourly rule looks at the newest six hours. Older hours are the daily rule's job.
- A slow drift, a few percent a week, is below every dial on purpose. That is a report, not a page.
- A new account is not judged at once. `hourly_spike` waits for a full day of hourly data, `daily_anomaly` for 5 days of the last 7, `absolute_cap` projects once three complete days in the month hold data, and `percent_increase` waits until the data reaches back two of its windows.

An account with no usual spend is the exception. When Cost Explorer's own answer shows that the days before were published and empty, and the account was connected on an earlier day, a day (or hour) counts as a start of spend if it is at least $0.50 above the highest day of the 35 days before, and that day was $0 or the rule's usual ratio is passed as well. The alert then states dollars, not a percentage. The cases in this repository do not cover starts yet.

And what we know can go wrong:

- An account that spends less on weekends can get a `daily_anomaly` alert every Monday. It happens when a weekend day costs at most 19 % of a weekday at the default 30 % dial, 54 % at 15 %, 83 % at 5 %. `SPEC.md` §4.2 gives the formula.
- When hourly data stops and later starts again, the days at the gap read only their partial hours, and read low. `SPEC.md` §1.
- On the first or the last day of hourly data, a daily row that holds only a credit hides that day's usage. `SPEC.md` §1.
- When hourly data stops, detection waits up to 72 hours before it follows the daily data. We are told when we notice hourly data has stopped. You are not. `SPEC.md` §2.
- After that switch, `percent_increase` stays quiet for up to two of its windows. `SPEC.md` §2. When hourly data first arrives on an account with daily history, it waits two windows, and a day more if the first hourly day also has a daily row. `SPEC.md` §4.3.
- A gap in hourly data reads as free hours. After it, a flat hour can trip `hourly_spike`. `SPEC.md` §4.5. A missing day in `percent_increase`'s earlier window reads as a free day the same way, and flat spend can read as a rise. `SPEC.md` §4.3.
- Newest data is set by any service, the Cost Explorer fee included. If the fee lands before the usage, the day we judge reads low. The same goes for where hourly history begins: on a new account, a fee or a credit hours before the first usage starts `hourly_spike`'s clock early, and the missing hours read as free. `SPEC.md` §2.
- Record types we have not seen in our data, such as monthly fees, Savings Plans or discounts, count as spend. A fee booked on the 1st would read as a spike that day, lift the week's mean after it, and swell the month's projection. A negative row, such as a discount, eats the baseline the way a credit does. `SPEC.md` §2.
- A job that runs once a month alerts every month. `hourly_spike` remembers a day and `daily_anomaly` a week.
- On daily data, a cap alert about today says "on track for" a number that is money already spent. `SPEC.md` §4.6.

## Status

Draft. The thresholds quoted as defaults are today's product defaults and may move. The shape of each rule is what we commit to.

## License

[PolyForm Shield 1.0.0](LICENSE.md). In short: you may read it, run it and build on it, but not to provide a product that competes with watchmy.cloud, even a free one. If you pass it on, pass the license and its notice with it. The short version is not the license. `LICENSE.md` governs.

We do not accept pull requests. Issues are welcome: if a rule or a proof is wrong, tell us.
