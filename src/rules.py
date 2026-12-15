import re
import json
from pathlib import Path
from datetime import datetime

COUNTRIES = dict.fromkeys(["us", "usa", "united states"], "US")
COUNTRIES.update({"india": "IN", "in": "IN", "uk": "GB", "united kingdom": "GB",
                  "germany": "DE", "uae": "AE"})
RULES = json.loads((Path(__file__).resolve().parents[1] / "rules.json").read_text())

TEAMS = ["Service", "Renewals", "Onboarding", "Account Management", "Win-back",
         "Enterprise Sales", "Inside Sales", "Marketing Nurture", "Reactivation"]

NUMERIC = {"passive_cap", "window_days", "mql", "sql", "enterprise_size",
           "enterprise_amount", "renewal_days", "urgent_days", "onboarding_days"}
STAGES = {"Support escalation", "Renewal due", "New customer", "Active customer",
          "Lapsed customer", "Suppressed", "Opportunity", "SQL", "Lost", "Dormant",
          "MQL", "Subscriber"}


def queue_filename(team):
    return team.lower().replace(" ", "_") + ".csv"


def validate_rules(rules):
    expected = NUMERIC | {"version", "weights", "policy"}
    if not isinstance(rules, dict) or set(rules) != expected:
        raise ValueError("Missing or unexpected rule settings")
    if not isinstance(rules["version"], str) or not rules["version"].strip():
        raise ValueError("Expected a nonempty version")
    for key in NUMERIC:
        if type(rules[key]) is not int or not 0 <= rules[key] <= 10**9:
            raise ValueError(f"Invalid integer setting {key}")
    if not (rules["passive_cap"] < rules["mql"] < rules["sql"]
            and rules["urgent_days"] <= rules["renewal_days"]
            and min(rules["window_days"], rules["enterprise_size"], rules["enterprise_amount"]) > 0):
        raise ValueError("Inconsistent thresholds or windows")
    weights = rules["weights"]
    if not isinstance(weights, dict) or not weights:
        raise ValueError("Missing activity weights")
    for name, points in weights.items():
        if (not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name)
                or type(points) is not int or not 0 <= points <= 10**9):
            raise ValueError(f"Invalid weight for {name}")
    policy = rules["policy"]
    if not isinstance(policy, dict) or set(policy) != STAGES:
        raise ValueError("Invalid routing stages")
    fixed = {"Support escalation": "Service", "Renewal due": "Renewals",
             "Suppressed": "Marketing Nurture"}
    general_teams = [t for t in TEAMS if t not in ("Service", "Renewals")] + ["Sales"]
    for stage, entry in policy.items():
        if not isinstance(entry, dict) or set(entry) != {"team", "action"}:
            raise ValueError(f"Invalid policy for {stage}")
        allowed = [fixed[stage]] if stage in fixed else general_teams
        if (entry["team"] not in allowed or not isinstance(entry["action"], str)
                or not entry["action"].strip()):
            raise ValueError(f"Invalid owner or action for {stage}")


def parse_date(value):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"invalid date {value}")


def clean(table, raw, today, rules=RULES):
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
        "severity": "Low Medium High".split(), "activity_type": rules["weights"]
    }.items():
        if key in row:
            row[key] = row[key].lower() if key == "activity_type" else row[key].title()
            if row[key] not in choices:
                raise ValueError(f"invalid {key}")
    return row


def select_stage(status, score, idle, urgent, renewal, age, expired, deal, lost, rules=RULES):
    if urgent:
        return "Support escalation", 1, "Escalated or unresolved high severity ticket"
    if renewal is not None and renewal <= rules["renewal_days"]:
        return "Renewal due", 1 if renewal <= rules["urgent_days"] else 2, f"Contract ends in {renewal} days"
    if age is not None:
        if age <= rules["onboarding_days"]:
            return "New customer", 2, f"First purchase {age} days ago"
        return "Active customer", 3, "Active subscription"
    if expired:
        return "Lapsed customer", 2, "All contracts expired"
    if status == "Disqualified":
        return "Suppressed", 4, "Review only - do not contact"
    if deal >= 0:
        return "Opportunity", 1, f"Open opportunity worth USD {deal}"
    if score >= rules["sql"] or status == "Qualified":
        return "SQL", 2, f"Score {score}, CRM status {status}"
    if lost or status == "Lost":
        return "Lost", 3, "Past loss without current sales qualification"
    if idle >= rules["window_days"]:
        return "Dormant", 3, f"Inactive for {idle} days"
    if score >= rules["mql"]:
        return "MQL", 2, f"Engagement score {score}"
    return "Subscriber", 4, f"Engagement score {score}"


def route(status, size, score, idle, urgent, renewal, age, expired, deal, lost, rules=RULES):
    stage, priority, reason = select_stage(status, score, idle, urgent, renewal,
                                           age, expired, deal, lost, rules)
    owner = rules["policy"][stage]["team"]
    if owner == "Sales":
        enterprise = (size or 0) >= rules["enterprise_size"] or deal >= rules["enterprise_amount"]
        owner = "Enterprise Sales" if enterprise else "Inside Sales"
    return stage, owner, priority, reason


def classify(person, rules=RULES):
    deal = person["largest_deal"]
    customer = person["first_order"] is not None
    status = person["lead_status"]
    stage, team, priority, reason = route(
        status, person["company_size"], person["score"], person["idle"],
        person["urgent_since"], person["renewal_days"], person["age"], customer,
        deal if deal is not None else -1, person["lost"], rules)
    action = rules["policy"][stage]["action"]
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
