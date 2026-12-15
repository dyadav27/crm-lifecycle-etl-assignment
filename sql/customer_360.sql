-- Summarize each child table independently to avoid multiplying revenue.
CREATE TABLE customer_360 AS
WITH engagement AS (
  SELECT lead_id, max(activity_date) last_activity,
         max(CASE WHEN activity_type='demo_request' THEN activity_date END) last_demo,
         sum(CASE WHEN activity_type IN ('email_open','web_visit') THEN points ELSE 0 END) passive,
         sum(CASE WHEN activity_type NOT IN ('email_open','web_visit') THEN points ELSE 0 END) intent
  FROM activities GROUP BY lead_id
), subscriptions AS (
  SELECT lead_id, min(order_date) first_order, sum(amount) ltv,
         min(CASE WHEN contract_end_date>=:today THEN contract_end_date END) next_expiry,
         max(contract_end_date) last_expiry
  FROM orders GROUP BY lead_id
), support AS (
  SELECT lead_id, count(*) outstanding,
         min(CASE WHEN status='Escalated' OR severity='High' THEN opened_date END) urgent_since
  FROM tickets WHERE status!='Closed' GROUP BY lead_id
), deals AS (
  SELECT lead_id, max(stage='Closed Lost') lost,
         max(CASE WHEN stage NOT LIKE 'Closed%' THEN amount END) largest_deal,
         min(CASE WHEN stage NOT LIKE 'Closed%' THEN close_date END) next_close
  FROM opportunities GROUP BY lead_id
)
SELECT l.*, :today as_of, :version rule_version,
       last_activity, last_demo, coalesce(intent,0) intent_points, coalesce(passive,0) passive_raw,
       min(:passive_cap,coalesce(passive,0)) passive_points,
       coalesce(intent,0)+min(:passive_cap,coalesce(passive,0)) score,
       cast(julianday(:today)-julianday(max(created_date,coalesce(last_activity,created_date))) AS INTEGER) idle,
       first_order, coalesce(ltv,0) ltv, next_expiry, last_expiry,
       cast(julianday(next_expiry)-julianday(:today) AS INTEGER) renewal_days,
       coalesce(next_expiry<=date(:today,'+'||:renewal_days||' days'),0) renewal_due,
       CASE WHEN next_expiry IS NOT NULL THEN cast(julianday(:today)-julianday(first_order) AS INTEGER) END age,
       CASE WHEN first_order IS NULL THEN 'Prospect' WHEN next_expiry IS NULL THEN 'Former customer'
            ELSE 'Customer' END relationship,
       coalesce(outstanding,0) open_tickets, urgent_since,
       cast(julianday(:today)-julianday(urgent_since) AS INTEGER) ticket_age,
       (urgent_since IS NOT NULL OR lead_status='Disqualified') commercial_hold,
       largest_deal, next_close, coalesce(lost,0) lost
FROM leads l LEFT JOIN engagement USING(lead_id)
LEFT JOIN subscriptions USING(lead_id) LEFT JOIN support USING(lead_id)
LEFT JOIN deals USING(lead_id)
