# How I judge a run

Read [quality.json](../output/quality.json) alongside the [exception list](../output/exceptions.csv). A passing run can still need urgent human follow-up. The exception list is a subset of rejects, never a second assignment for a customer.

## Acceptance checks for 16 November 2026

| Measure | Observed | Release rule |
|---|---:|---|
| Input reconciliation | 1,428 loaded + 10 merged + 33 rejected = 1,471 | Balance each extract separately |
| Unique queue assignments | 240 / 240 accepted people | Exactly one row per person in the correct team file, with reason and action |
| Urgent service coverage | 7 / 7 matched people | Service owns every urgent case with a known identity |
| Commercial holds | 18 people | All urgent and disqualified people on hold, no contact details in Suppressed rows |
| Renewal visibility | 7 / 7 due people | Every due person flagged, five with Renewals and two with Service |
| Spend reconciliation | $2,760,000 | Total queue lifetime spend equals accepted orders |
| Repeatability | Tested on two runs | Same reports and no duplicate assignments |

The pipeline rereads all nine staged CSVs before publication and compares them to the cleaned source tables. A mismatch in these business checks blocks the run. Repeatability is checked by the test suite. These checks measure adherence to the documented policy. Only a business review can tell us whether the policy selects the right action.

## What needs attention despite a passing run

* Eight raw tickets are urgent. Seven matched people. T00082 has no known parent, so Service must verify the source case immediately. No invented customer or inferred contact details.
* Two unmatched orders account for $18,000 of $2,778,000 raw spend. Revenue Operations is a proposed reviewer for these records. Keep the amount separate until identity is resolved. This reviewer is outside the nine lead queues.
* 49 of 79 sales assignments lack a reliable phone. Measure contactability separately from ownership. Confirm available channels and permission before outreach.
* The 33 rejects represent 2.24% of raw records. A low reject rate can conceal high-impact events. Review critical exceptions before routine cleanup.

## Business validation after deployment

Ask each team to review a sample of assignments, including exceptions and cases near score 60. Record intended owner, actual owner and override reason. Track agreement by team and inspect every missed escalation. For scoring, compare the share of newly qualified prospects opening a new opportunity within 30 days by score band. Exclude existing opportunities and wait for a full observation window. For retention, track renewed contracts divided by contracts due after a fixed grace period. Compare similar cohorts and report sample sizes. The single snapshot cannot establish conversion lift or churn reduction.
