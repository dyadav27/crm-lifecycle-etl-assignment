# How I judge a run

Read [quality.json](../output/quality.json) alongside the [exception list](../output/exceptions.csv). A passing run can still need urgent human follow-up. The exception list is a subset of rejects, never a second assignment for a customer.

## What the sales queue means

On 16 November 2026, 26 of 56 SQL leads were already Qualified in the CRM. The other 30
qualified through scoring alone (21 Working and 9 New). Nine of those 30 scored exactly
60. Review those nine first when assessing the threshold. Compare later sales acceptance
and opportunity creation by source status before changing it. This snapshot cannot
establish a conversion lift.

```sql
SELECT lead_status, count(*) AS sql_leads, sum(score = 60) AS at_baseline_cutoff
FROM routes WHERE stage = 'SQL' GROUP BY lead_status;
```

## References used in the follow-up review

- [HubSpot lifecycle stages](https://knowledge.hubspot.com/records/use-lifecycle-stages) distinguish lifecycle stage from lead status. Here SQL means ready for sales review. The 70 Subscriber rows indicate low engagement. Verify consent separately before marketing outreach.
- [Kimball on grain](https://www.kimballgroup.com/data-warehouse-business-intelligence-resources/kimball-techniques/dimensional-modeling-techniques/grain/) informs the reconciliation unit. Aggregate accepted orders per canonical lead before comparing spend. A lead with no orders contributes zero.
- [dbt data tests](https://docs.getdbt.com/docs/build/data-tests) inspired the failing-row checks implemented in Python and SQLite. Publication stops on a mismatched lead's spend, team, stage or priority, even when totals balance. This checks export fidelity. Business scenarios separately test the routing rules.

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
