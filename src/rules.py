import re
from datetime import datetime

COUNTRIES = dict.fromkeys(["us", "usa", "united states"], "US")
COUNTRIES.update({"india": "IN", "in": "IN", "uk": "GB", "united kingdom": "GB",
                  "germany": "DE", "uae": "AE"})
WEIGHTS = dict(email_open=2, web_visit=5, form_submit=20, call=15, meeting=35, demo_request=60)
TEAMS = ["Service", "Renewals", "Onboarding", "Account Management", "Win-back",
         "Enterprise Sales", "Inside Sales", "Marketing Nurture", "Reactivation"]
SQL_THRESHOLD = 60


def parse_date(value):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"invalid date {value}")


def clean(table, raw, today):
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
        digits = re.sub(r"\D", "", row["phone"])
        row["phone"] = ("+" + digits if re.fullmatch(r"91\d{10}", digits)
                        else "+1" + digits if len(digits) == 10 else None)
        row["country"] = COUNTRIES.get(row["country"].lower())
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


def route(status, size, score, idle, urgent, renewal, age, expired, deal, lost):
    if urgent:
        return "Support escalation", "Service", 1, "Escalated or unresolved high severity ticket"
    if renewal is not None and renewal <= 30:
        return "Renewal due", "Renewals", 1, f"Contract ends in {renewal} days"
    if age is not None:
        if age <= 30:
            return "New customer", "Onboarding", 2, f"First purchase {age} days ago"
        return "Active customer", "Account Management", 3, "Active subscription"
    if expired:
        return "Lapsed customer", "Win-back", 2, "All contracts expired"
    if status == "Disqualified":
        return "Suppressed", "Marketing Nurture", 4, "Review only - do not contact"
    team = "Enterprise Sales" if (size or 0) >= 500 or deal >= 50000 else "Inside Sales"
    if deal >= 0:
        return "Opportunity", team, 1, f"Open opportunity worth USD {deal}"
    if score >= SQL_THRESHOLD or status == "Qualified":
        return "SQL", team, 2, f"Score {score}, CRM status {status}"
    if lost or status == "Lost":
        return "Lost", "Reactivation", 3, "Past loss without current sales qualification"
    if idle >= 90:
        return "Dormant", "Reactivation", 3, f"Inactive for {idle} days"
    if score >= 25:
        return "MQL", "Marketing Nurture", 2, f"Engagement score {score}"
    return "Subscriber", "Marketing Nurture", 4, f"Engagement score {score}"
