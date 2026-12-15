# Should older engagement count less?

**Recommendation.** Keep the current model in the queues. Review the 23 proposed handoffs with Sales before adopting decay. The trial shows a substantial change in workload. It cannot establish conversion lift from one snapshot.

## Controlled comparison on 16 November 2026

Run the standard pipeline to reproduce [all 240 comparisons](../output/scoring_comparison.csv) and [the 23 proposed handoffs](../output/team_changes.csv). The trial reuses cleaned activities, base weights, the same eligibility rules, the 25 and 60 thresholds and the same routing function. It never writes trial assignments into history or the nine queues.

Baseline counts days 0 through 89 equally. The trial multiplies each event by 1 on days 0-7, 0.75 on days 8-30, 0.50 on days 31-60 and 0.25 on days 61-89. Older events contribute zero. Both cap combined email and web points at 20 after weighting. Compare fractional scores directly. These bands are hypotheses about how interest fades.

| Metric | Current | Recency trial |
|---|---:|---:|
| Sales-qualified stage | 56 | 33 |
| Marketing-qualified stage | 1 | 24 |
| Inside Sales queue | 54 | 38 |
| Enterprise Sales queue | 25 | 18 |
| Marketing Nurture queue | 82 | 105 |
| Open opportunity stage | 23 | 23 |

177 scores fell. Only 23 people (9.6% of all contacts) changed team. All moved from SQL to MQL at priority 2. All 62 purchasers retained their owners. The sales queues shrink by 23/79 (29.1%), while the SQL stage shrinks by 23/56 (41.1%). The denominators differ because Sales also owns open opportunities.

## Who moves and why?

All 23 were New or Working. None had a demo, call or meeting in the scoring window. Fourteen submitted three forms and nine submitted two. Fourteen had some activity aged 0-7 days, but only four submitted a form that recently. Ask what each form captured before treating repeated submissions as buying intent. A pricing enquiry and a newsletter signup may merit different follow-up.

Two cases sit half a point below 60. L0060 fell from 80 to 59.5 (45 intent + 14.5 passive), with the last form on 27 October. L0220 fell from 79 to 59.5 (50 intent + 9.5 passive), with the last form on 10 November. Rounding before routing could change ownership.

Run both scores prospectively without changing contact policy. Track new opportunities within 30 days for the moved group versus retained SQLs, excluding existing deals and incomplete observation windows. Record rep overrides and sample sizes. A controlled rollout would be needed to estimate the effect of actually changing outreach.

## Scenario contracts

[Automated tests](../tests/test_scenarios.py) build five synthetic CSV feeds in a temporary directory and exercise cleaning, SQL aggregation, classification and exports. Both models must agree on these outcomes.

| Given | Expected decision | Business check |
|---|---|---|
| $120,000 customer, escalated medium ticket, renewal tomorrow | Service P1 | Hold selling and alert Renewals internally |
| Lost status and closed-lost deal, demo today | Inside Sales P2 | Fresh demo reaches 60 and requalifies the prospect |
| Existing active customer, meeting and demo | Account Management P3 | Score 95 does not restart acquisition |
| Disqualified prospect, meeting and demo | Marketing Nurture P4, suppressed | No exported contact details or sales qualification |
| Two active contracts and one expired order | Renewals P1 | Earliest active expiry in five days, one queue row, $15,000 lifetime spend |

For the overlap case, assume distinct contracts. Confirm whether successive orders replace prior contracts before deploying because the extract lacks a subscription identifier.
