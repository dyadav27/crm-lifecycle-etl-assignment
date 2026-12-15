SELECT stage, count(*) AS leads FROM routes GROUP BY stage ORDER BY leads DESC, stage;

SELECT team, priority, count(*) AS leads FROM routes GROUP BY team, priority ORDER BY team, priority;

SELECT count(*) AS due_customers, sum(ltv) AS renewal_ltv_usd
FROM routes WHERE renewal_days BETWEEN 0 AND 30;

SELECT source, sum(sql_plus) AS qualified, count(*) AS total,
       round(100.0 * avg(sql_plus), 2) AS pct_sql_plus
FROM leads JOIN routes USING(lead_id) GROUP BY source ORDER BY pct_sql_plus DESC, source;

SELECT r.lead_id, l.company, r.ltv, count(*) AS unresolved_high
FROM routes r JOIN leads l USING(lead_id) JOIN tickets t USING(lead_id)
WHERE t.severity='High' AND t.status <> 'Closed'
AND EXISTS (SELECT 1 FROM orders o WHERE o.lead_id=r.lead_id)
GROUP BY r.lead_id, l.company, r.ltv ORDER BY r.ltv DESC, r.lead_id;
-- Results for 2026-11-16 (USD)
-- stage | leads
-- Subscriber | 70
-- SQL | 56
-- Opportunity | 23
-- Active customer | 20
-- Lapsed customer | 15
-- New customer | 15
-- Suppressed | 11
-- Dormant | 10
-- Lost | 7
-- Support escalation | 7
-- Renewal due | 5
-- MQL | 1
--
-- team | priority | leads
-- Account Management | 3 | 20
-- Enterprise Sales | 1 | 8
-- Enterprise Sales | 2 | 17
-- Inside Sales | 1 | 15
-- Inside Sales | 2 | 39
-- Marketing Nurture | 2 | 1
-- Marketing Nurture | 4 | 81
-- Onboarding | 2 | 15
-- Reactivation | 3 | 17
-- Renewals | 1 | 5
-- Service | 1 | 7
-- Win-back | 2 | 15
--
-- due_customers | renewal_ltv_usd
-- 7 | 166000
--
-- source | qualified | total | pct_sql_plus
-- Paid Search | 23 | 34 | 67.65
-- Trade Show | 20 | 30 | 66.67
-- Referral | 21 | 34 | 61.76
-- Website | 23 | 40 | 57.5
-- Webinar | 19 | 34 | 55.88
-- Partner | 19 | 36 | 52.78
-- Outbound | 16 | 32 | 50.0
--
-- lead_id | company | ltv | unresolved_high
-- L0118 | Pioneer Finance 91 | 120000 | 1
-- L0139 | Apex Foods 36 | 60000 | 1
-- L0175 | Summit Labs 79 | 60000 | 1
-- L0228 | Apex Health 48 | 24000 | 1
-- L0133 | Cedar Studio 72 | 12000 | 1
-- L0037 | Pioneer Logistics 58 | 5000 | 1
-- L0123 | North Finance 65 | 5000 | 1
--
