"""Verify published work lists against clean source tables and surface rejected business events."""
import csv
import json
from datetime import timedelta

from .rules import TEAMS, queue_filename


def exceptions(rejects):
    for reject in rejects:
        raw = json.loads(reject["original"])
        dataset = reject["dataset"]
        if dataset == "tickets":
            status = (raw.get("status") or "").strip().lower()
            high = (raw.get("severity") or "").strip().lower() == "high"
            if status != "escalated" and not (high and status != "closed"):
                continue
            priority, owner, key = 1, "Service", "ticket_id"
            action = "Verify case immediately in source CRM and resolve identity before outreach"
        elif dataset == "orders":
            priority, owner, key = 2, "Revenue Operations", "order_id"
            action = "Verify order and account link before attributing spend"
        else:
            continue
        yield dict(priority=priority, review_owner=owner, source_id=raw.get(key),
                   source_lead=raw.get("lead_id"), raw_amount=raw.get("amount"),
                   reason=reject["reason"], action=action)


def evaluate(db, out, today, rules, counts):
    queues = {}
    for team in TEAMS:
        with (out / queue_filename(team)).open(encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                key = row["lead_id"]
                if key in queues or row["team"] != team or not row["next_action"] or not row["reason"]:
                    raise ValueError(f"Invalid queue assignment for {key}")
                queues[key] = row

    def ids(query, params=()):
        return {r[0] for r in db.execute(query, params)}

    leads = ids("SELECT lead_id FROM leads")
    urgent = ids("""SELECT lead_id FROM tickets WHERE status='Escalated'
                   OR (severity='High' AND status!='Closed')""")
    due = ids("SELECT lead_id FROM orders WHERE contract_end_date BETWEEN ? AND ?",
              (today.isoformat(), (today + timedelta(days=rules["renewal_days"])).isoformat()))
    suppressed = ids("SELECT lead_id FROM leads WHERE lead_status='Disqualified'")
    if set(queues) != leads:
        raise ValueError("Queue coverage differs from accepted leads")
    service = {k for k, r in queues.items() if r["team"] == "Service"}
    renewals = {k for k, r in queues.items() if r["team"] == "Renewals"}
    flagged = {k for k, r in queues.items() if r["renewal_due"] == "1"}
    holds = {k for k, r in queues.items() if r["commercial_hold"] == "1"}
    if service != urgent or holds != urgent | suppressed:
        raise ValueError("Service ownership or commercial hold mismatch")
    if flagged != due or renewals != due - urgent:
        raise ValueError("Renewal coverage mismatch")
    if any(r["stage"] == "Suppressed" and (r["phone"] or r["email"]) for r in queues.values()):
        raise ValueError("Suppressed contact exposed")
    spend = db.execute("SELECT coalesce(sum(amount),0) FROM orders").fetchone()[0]
    if sum(int(r["ltv"]) for r in queues.values()) != spend:
        raise ValueError("Queue lifetime spend mismatch")
    # A balanced total can hide spend attributed to the wrong person.
    for key, stage, team, priority, amount in db.execute("""
            SELECT l.lead_id, r.stage, r.team, r.priority, coalesce(o.spend, 0)
            FROM leads l
            LEFT JOIN routes r USING (lead_id)
            LEFT JOIN (SELECT lead_id, sum(amount) AS spend FROM orders GROUP BY lead_id) o
                USING (lead_id)"""):
        row = queues[key]
        if int(row["ltv"]) != amount:
            raise ValueError(f"Queue spend mismatch for {key}")
        if (row["stage"], row["team"], row["priority"]) != (stage, team, str(priority)):
            raise ValueError(f"Queue routing mismatch for {key}")
    sales = [r for r in queues.values() if r["team"] in ("Enterprise Sales", "Inside Sales")]
    return dict(accepted_people=len(leads), unique_assignments=len(queues),
                matched_urgent_people=len(urgent), service_owners=len(service),
                due_people=len(due), renewal_flags=len(flagged), due_in_service=len(due & urgent),
                commercial_holds=len(holds), accepted_spend_usd=spend,
                sales_people=len(sales), sales_without_phone=sum(not r["phone"] for r in sales),
                raw_rows=sum(v["raw"] for v in counts.values()),
                rejected_rows=db.execute("SELECT count(*) FROM rejects").fetchone()[0])
