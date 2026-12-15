import argparse
import csv
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path

from .rules import SQL_THRESHOLD, TEAMS, WEIGHTS, clean, route

ROOT = Path(__file__).resolve().parents[1]


def classify(lead, children, today):
    def days(value):
        return (today - date.fromisoformat(value)).days

    activities = children["activities"]
    score = sum(WEIGHTS[a["activity_type"]] for a in activities if days(a["activity_date"]) < 90)
    idle = min([days(lead["created_date"])] + [days(a["activity_date"]) for a in activities])
    orders = children["orders"]
    remaining = [-days(o["contract_end_date"]) for o in orders if days(o["contract_end_date"]) <= 0]
    renewal = min(remaining, default=None)
    age = max(days(o["order_date"]) for o in orders) if remaining else None
    urgent = any(t["status"] == "Escalated" or
                 (t["severity"] == "High" and t["status"] != "Closed") for t in children["tickets"])
    opps = children["opportunities"]
    deal = max((o["amount"] for o in opps if not o["stage"].startswith("Closed")), default=-1)
    lost = any(o["stage"] == "Closed Lost" for o in opps)
    stage, team, priority, reason = route(lead["lead_status"], lead["company_size"], score,
                                        idle, urgent, renewal, age, bool(orders), deal, lost)
    return dict(lead_id=lead["lead_id"], score=score, stage=stage, team=team, priority=priority,
                reason=reason, ltv=sum(o["amount"] for o in orders), renewal_days=renewal,
                sql_plus=int(bool(orders) or (lead["lead_status"] != "Disqualified" and
                             (deal >= 0 or score >= SQL_THRESHOLD or lead["lead_status"] == "Qualified"))))


def extract(folder, today):
    tables, columns, aliases, rejects = {}, {}, {}, []
    for name in ["leads", "activities", "opportunities", "orders", "tickets"]:
        rows, seen = [], set()
        before = len(rejects)
        with (folder / f"{name}.csv").open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            columns[name] = reader.fieldnames
            key = reader.fieldnames[0]
            for raw in reader:
                try:
                    row = clean(name, raw, today)
                    if row[key] in seen:
                        raise ValueError(f"duplicate {key}")
                    if name != "leads":
                        if row["lead_id"] not in aliases:
                            raise ValueError("unknown or rejected lead")
                        row["lead_id"] = aliases[row["lead_id"]]
                    seen.add(row[key])
                    rows.append(row)
                except ValueError as error:
                    rejects.append(dict(dataset=name, line=reader.line_num, reason=str(error),
                                        original=json.dumps(raw)))
        valid = len(rows)
        if name == "leads":
            people = {}
            for row in sorted(rows, key=lambda r: (r["created_date"], r["lead_id"])):
                person = people.setdefault(row["email"], row)
                aliases[row["lead_id"]] = person["lead_id"]
                for field in ["phone", "company_size", "country", "owner"]:
                    if not person[field]:
                        person[field] = row[field]
            rows = list(people.values())
        rejected = len(rejects) - before
        print(f"{name}: raw={valid+rejected} valid={valid} merged={valid-len(rows)} rejected={rejected}")
        tables[name] = rows
    tables["aliases"] = [dict(source_id=k, lead_id=v) for k, v in aliases.items()]
    columns["aliases"] = ["source_id", "lead_id"]
    tables["rejects"] = rejects
    columns["rejects"] = ["dataset", "line", "reason", "original"]
    return tables, columns


def export(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(today, folder=ROOT / "data/raw", out=ROOT / "output"):
    out.mkdir(exist_ok=True, parents=True)
    tables, columns = extract(folder, today)
    children = defaultdict(lambda: defaultdict(list))
    for name in ["activities", "opportunities", "orders", "tickets"]:
        for row in tables[name]:
            children[row["lead_id"]][name].append(row)
    leads = tables["leads"]
    if not leads:
        raise ValueError("No usable leads")
    routes = [classify(l, children[l["lead_id"]], today) for l in leads]
    tables["routes"] = routes
    columns["routes"] = list(routes[0])
    print(f"routed={len(routes)} as_of={today}")
    with closing(sqlite3.connect(out / "crm.db")) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN")
        for name in reversed(tables):
            db.execute(f"DROP TABLE IF EXISTS {name}")
        for name, rows in tables.items():
            fields = columns[name]
            definitions = []
            for field in fields:
                if not field.isidentifier():
                    raise ValueError(field)
                kind = "INTEGER" if field in ("amount", "company_size", "score", "priority",
                                              "ltv", "renewal_days", "sql_plus", "line") else "TEXT"
                if field == fields[0] and name != "rejects":
                    kind += " PRIMARY KEY"
                if field == "lead_id" and name != "leads":
                    kind += " REFERENCES leads(lead_id)"
                definitions.append(f"{field} {kind}")
            db.execute(f"CREATE TABLE {name} ({','.join(definitions)})")
            marks = ",".join("?" for _ in fields)
            db.executemany(f"INSERT INTO {name} VALUES ({marks})",
                           [[r[f] for f in fields] for r in rows])
            print(f"loaded {name}={len(rows)}")
        db.row_factory = sqlite3.Row
        for team in TEAMS:
            result = db.execute("""SELECT r.*, first_name,last_name,email,phone,company
                                   FROM routes r JOIN leads USING(lead_id)
                                   WHERE team=? ORDER BY priority,ltv DESC,score DESC,lead_id""", (team,))
            export(out / (team.lower().replace(" ", "_") + ".csv"),
                   [c[0] for c in result.description], map(dict, result))
        export(out / "rejects.csv", columns["rejects"], tables["rejects"])
        sql = (ROOT / "sql/analytics.sql").read_text().split("-- Results")[0]
        with (out / "analytics.txt").open("w", encoding="utf-8") as report:
            for query in sql.strip().rstrip(";").split(";"):
                result = db.execute(query)
                print(" | ".join(c[0] for c in result.description), file=report)
                for row in result:
                    print(" | ".join(map(str, row)), file=report)
                print(file=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    run(parser.parse_args().as_of)

