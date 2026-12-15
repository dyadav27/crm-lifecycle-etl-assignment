import re
import json
from pathlib import Path
from datetime import datetime

COUNTRIES = dict.fromkeys(["us", "usa", "united states"], "US")
COUNTRIES.update({"india": "IN", "in": "IN", "uk": "GB", "united kingdom": "GB",
                  "germany": "DE", "uae": "AE"})
RULES = json.loads((Path(__file__).resolve().parents[1] / "rules.json").read_text())
WEIGHTS = RULES["weights"]
TEAMS = ["Service", "Renewals", "Onboarding", "Account Management", "Win-back",
         "Enterprise Sales", "Inside Sales", "Marketing Nurture", "Reactivation"]



def parse_date(value):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"invalid date {value}")


def clean(table, raw, today):
    if None in raw or None in raw.values():
        raise ValueError("incorrect field count")
    row = {k: v.strip() for k, v in raw.items()}
    for key, value in row.items():
        if key.endswith("_id") and not value:
            raise ValueError(f"missing {key}")
        if key.endswith("_date"):
            day = parse_date(value)
            expected = key == "close_date" and not row["stage"].lower().startswith("closed")
            if day > today and key != "contract_end_date" and not expected:
                raise ValueError(f"future {key}")
            row[key] = day.isoformat()
    if table == "leads":
        email = row["email"].lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email):
            raise ValueError("missing or invalid email")
        row["email"] = email
        row["country"] = COUNTRIES.get(row["country"].lower())
        row["phone_raw"] = row["phone"]
        number = re.sub(r"[() -]", "", row["phone"])
        if re.fullmatch(r"\+[1-9]\d{7,14}", number):
            row["phone"] = number
        elif row["country"] == "US" and re.fullmatch(r"\d{10}", number):
            row["phone"] = "+1" + number
        else:
            row["phone"] = None
        size = row["company_size"]
        row["company_size"] = int(size) if size.isdecimal() and int(size) else None
        for key in ["first_name", "last_name"]:
            row[key] = row[key].title()
    if "amount" in row:
        if not re.fullmatch(r"\$?(?:\d+|\d{1,3}(?:,\d{3})+)", row["amount"]):
            raise ValueError("invalid whole-dollar amount")
        row["amount"] = int(row["amount"].replace(",", "").lstrip("$"))
    if table == "orders" and row["contract_end_date"] < row["order_date"]:
        raise ValueError("contract ends before purchase")
    for key, choices in {
        "lead_status": "New Working Qualified Converted Lost Disqualified".split(),
        "stage": ["Qualification", "Proposal", "Negotiation", "Closed Won", "Closed Lost"],
        "status": "Open Pending Escalated Closed".split(),
        "severity": "Low Medium High".split(), "activity_type": WEIGHTS
    }.items():
        if key in row:
            row[key] = row[key].lower() if key == "activity_type" else row[key].title()
            if row[key] not in choices:
                raise ValueError(f"invalid {key}")
    return row


def route(status, size, score, idle, urgent, renewal, age, expired, deal, lost, rules=RULES):
    if urgent:
        return "Support escalation", "Service", 1, "Escalated or unresolved high severity ticket"
    if renewal is not None and renewal <= rules["renewal_days"]:
        return "Renewal due", "Renewals", 1 if renewal <= rules["urgent_days"] else 2, f"Contract ends in {renewal} days"
    if age is not None:
        if age <= rules["onboarding_days"]:
            return "New customer", "Onboarding", 2, f"First purchase {age} days ago"
        return "Active customer", "Account Management", 3, "Active subscription"
    if expired:
        return "Lapsed customer", "Win-back", 2, "All contracts expired"
    if status == "Disqualified":
        return "Suppressed", "Marketing Nurture", 4, "Review only - do not contact"
    team = "Enterprise Sales" if (size or 0) >= rules["enterprise_size"] or deal >= rules["enterprise_amount"] else "Inside Sales"
    if deal >= 0:
        return "Opportunity", team, 1, f"Open opportunity worth USD {deal}"
    if score >= rules["sql"] or status == "Qualified":
        return "SQL", team, 2, f"Score {score}, CRM status {status}"
    if lost or status == "Lost":
        return "Lost", "Reactivation", 3, "Past loss without current sales qualification"
    if idle >= rules["window_days"]:
        return "Dormant", "Reactivation", 3, f"Inactive for {idle} days"
    if score >= rules["mql"]:
        return "MQL", "Marketing Nurture", 2, f"Engagement score {score}"
    return "Subscriber", "Marketing Nurture", 4, f"Engagement score {score}"

ACTIONS = {
    "Support escalation": "Resolve urgent ticket before commercial contact",
    "Renewal due": "Review contract and confirm renewal plans",
    "New customer": "Check setup and schedule onboarding",
    "Active customer": "Review adoption at next account check-in",
    "Lapsed customer": "Review lapse reason before win-back",
    "Suppressed": "Internal review only. Do not contact",
    "Opportunity": "Confirm deal next step and closing date",
    "SQL": "Review intent and arrange discovery",
    "Lost": "Check loss reason before re-engagement",
    "Dormant": "Review reactivation eligibility",
    "MQL": "Select follow-up based on recent activity",
    "Subscriber": "Check consent before introductory nurture",
}


def classify(person, rules=RULES):
    deal = person["largest_deal"]
    customer = person["first_order"] is not None
    status = person["lead_status"]
    stage, team, priority, reason = route(
        status, person["company_size"], person["score"], person["idle"],
        person["urgent_since"], person["renewal_days"], person["age"], customer,
        deal if deal is not None else -1, person["lost"], rules)
    action = ACTIONS[stage]
    if stage == "Support escalation":
        reason += f" open {person['ticket_age']} days"
        if person["renewal_due"]:
            action += f". Coordinate internally with Renewals (due in {person['renewal_days']} days)"
    elif person["commercial_hold"]:
        action = "Internal review only. Do not contact"
    elif person["open_tickets"]:
        action = "Check outstanding ticket first. " + action
    if stage in ("Opportunity", "SQL"):
        reason += f". Employees {person['company_size'] or 'unknown'}"
    qualified = customer or (status != "Disqualified" and (
        deal is not None or person["score"] >= rules["sql"] or status == "Qualified"))
    return dict(lead_id=person["lead_id"], stage=stage, team=team, priority=priority,
                reason=reason, next_action=action, sql_plus=int(qualified))
