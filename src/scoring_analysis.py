"""Counterfactual scoring only. Keep production decisions and snapshots unchanged."""
from collections import defaultdict
from datetime import date

from .rules import classify


def multiplier(days):
    if days < 0 or days >= 90:
        return 0
    if days <= 7:
        return 1
    if days <= 30:
        return 0.75
    if days <= 60:
        return 0.5
    return 0.25


def compare(db, today, rules):
    totals = defaultdict(lambda: [0, 0])
    forms = defaultdict(list)
    for key, activity, day, points in db.execute(
            "SELECT lead_id,activity_type,activity_date,points FROM activities"):
        age = (today - date.fromisoformat(day)).days
        if activity == "form_submit" and 0 <= age < 90:
            forms[key].append(day)
        passive = activity in ("email_open", "web_visit")
        totals[key][int(passive)] += points * multiplier(age)

    for row in db.execute("SELECT * FROM routes ORDER BY lead_id"):
        intent, passive = totals[row["lead_id"]]
        passive = min(passive, rules["passive_cap"])
        trial = dict(row, score=intent + passive, intent_points=intent, passive_points=passive)
        decision = classify(trial, rules)
        yield dict(lead_id=row["lead_id"], as_of=today, crm_status=row["lead_status"],
                   last_activity=row["last_activity"], last_demo=row["last_demo"],
                   forms_90d=len(forms[row["lead_id"]]),
                   last_form_90d=max(forms[row["lead_id"]], default=None),
                   baseline_intent=row["intent_points"], baseline_passive=row["passive_points"],
                   weighted_intent=intent, weighted_passive=passive,
                   baseline_score=row["score"], weighted_score=trial["score"],
                   baseline_stage=row["stage"], weighted_stage=decision["stage"],
                   baseline_team=row["team"], weighted_team=decision["team"],
                   baseline_priority=row["priority"], weighted_priority=decision["priority"],
                   team_changed=int(row["team"] != decision["team"]))
