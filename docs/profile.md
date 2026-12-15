# What the snapshot tells us

As of 16 November 2026, 1,471 input rows reconcile to 1,428 retained business rows, 10 merged identities and 33 rejects. The 240 unique contacts include 62 purchasers, 44 with an active subscription and 18 whose contracts have all expired. Of the 18 former customers, 15 go to Win-back and three go to Service because urgent support takes precedence. Their 66 accepted orders total $2,760,000.

## Investigate dates before deleting history

| Event before CRM creation | Records |
|---|---:|
| Activity | 59 |
| Order | 36 |
| Support opening | 20 |
| Opportunity close | 33 |

Thirty-five purchasers have at least one earlier order. L0175 purchased on 28 November 2025 but entered the CRM on 2 September 2026. Imports could explain this pattern. Ask whether created_date means first contact or date entered into this CRM. Keep linked events and flag them. The 46 early activities in the scoring window matter. Excluding them would push L0074 and L0112 below 60 under the original scoring model.

Of 240 contacts, 63 have no phone and 97 have a number we cannot normalize confidently. Of those 97, 31 have ten digits without an international prefix outside the US. The earlier approach guessed +1 for all 31. Keep missing or unverified numbers out of call lists.

## Compare decisions

The following scenarios use identical input, a 90-day window and the same CRM Qualified override. Counts refer to the SQL stage only.

| Passive points | Sales threshold | SQL stage |
|---|---:|---:|
| Unlimited | 60 | 56 |
| Unlimited | 70 | 50 |
| Capped at 20 | 60 | 56 |
| Capped at 20 | 70 | 47 |

The cap reduces 22 scores. At 70, L0096, L0117 and L0150 move below threshold only with the cap. All nine affected prospects score 60 under the cap, with 40 intent points and 20 passive points. A higher cutoff would move them to MQL. Keep 60 pending evidence on subsequent conversion. Just one lead is MQL at baseline. Check how this sample was constructed before tuning the thresholds to produce a particular funnel shape. The time window already limits stale engagement. Further decay would require assumptions about the sales cycle.

## Keep renewals visible during support

Seven customers have $166,000 in historical spend and a contract ending within 30 days. Of these, L0175 and L0139 account for $120,000 (72.3%). Their open high-severity tickets take precedence. Service coordinates with Renewals internally. The other five go to Renewals, including three due in seven days or less. This measures lifetime spend associated with upcoming expiries. The extracts do not establish future renewal revenue or churn probability.

Paid Search leads the source ranking by less than one percentage point. Check lead volume, acquisition cost and subsequent wins before changing channel spend.
