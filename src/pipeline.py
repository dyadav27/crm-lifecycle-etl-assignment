import argparse
import csv
import json
import sqlite3
from collections import Counter
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from datetime import date
from pathlib import Path

from .publication import publication
from .scoring_analysis import compare
from .evaluation import evaluate, exceptions
from .rules import RULES, TEAMS, classify, clean, queue_filename, validate_rules

ROOT = Path(__file__).resolve().parents[1]


SCHEMA = {
    "leads": "lead_id first_name last_name email phone company company_size industry country source lead_status created_date owner",
    "activities": "activity_id lead_id activity_type activity_date",
    "opportunities": "opp_id lead_id stage amount close_date",
    "orders": "order_id lead_id order_date amount contract_end_date",
    "tickets": "ticket_id lead_id opened_date status severity",
}


def extract(folder, today, rules):
    digest = sha256()
    counts = {}
    tables, columns, aliases, rejects = {}, {}, {}, []
    for name, schema in SCHEMA.items():
        rows, seen = [], set()
        before = len(rejects)
        # Hash and parse the same bytes, including the original BOM and line endings.
        source = (folder / f"{name}.csv").read_bytes()
        digest.update(source)
        with TextIOWrapper(BytesIO(source), encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            fields = schema.split()
            if reader.fieldnames != fields:
                raise ValueError(f"Unexpected header in {name}")
            columns[name] = fields
            if name == "leads":
                columns[name].append("phone_raw")
            if name == "activities":
                columns[name].append("points")
            key = columns[name][0]
            total = 0
            for raw in reader:
                total += 1
                try:
                    row = clean(name, raw, today, rules)
                    if row[key] in seen:
                        raise ValueError(f"duplicate {key}")
                    if name != "leads":
                        if row["lead_id"] not in aliases:
                            raise ValueError("unknown or rejected lead")
                        row["lead_id"] = aliases[row["lead_id"]]
                    if name == "activities":
                        age = (today - date.fromisoformat(row["activity_date"])).days
                        weight = rules["weights"][row["activity_type"]]
                        row["points"] = weight if age < rules["window_days"] else 0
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
                if row["lead_status"] == "Disqualified":
                    person["lead_status"] = "Disqualified"
                if not person["phone"] and row["phone"]:
                    person["phone"], person["phone_raw"] = row["phone"], row["phone_raw"]
                for field in ["company_size", "country", "owner"]:
                    if not person[field]:
                        person[field] = row[field]
            rows = list(people.values())
        rejected = len(rejects) - before
        loaded = len(rows)
        merged = valid - loaded
        print(f"{name}: raw={total} valid={valid} merged={merged} rejected={rejected}")
        counts[name] = dict(raw=total, loaded=loaded, merged=merged, rejected=rejected)
        tables[name] = rows
    tables["aliases"] = [dict(source_id=k, lead_id=v) for k, v in aliases.items()]
    columns["aliases"] = ["source_id", "lead_id"]
    tables["rejects"] = rejects
    columns["rejects"] = ["dataset", "line", "reason", "original"]
    return tables, columns, counts, digest.hexdigest()


def export(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def quality_issues(db):
    for table, field in [("activities", "activity_date"), ("orders", "order_date"),
                         ("tickets", "opened_date"), ("opportunities", "close_date")]:
        key = SCHEMA[table].split()[0]
        for row in db.execute(f"SELECT lead_id,{key},{field} FROM {table} JOIN leads USING(lead_id) "
                              f"WHERE {field}<created_date ORDER BY {key}"):
            yield dict(lead_id=row[0], record=row[1], issue=field + " before CRM creation", value=row[2])
    for row in db.execute("SELECT * FROM leads ORDER BY lead_id"):
        for field in ("phone", "country", "company_size"):
            if row[field] is None:
                value = row["phone_raw"] if field == "phone" else ""
                issue = "unverified phone" if value else "missing or invalid " + field
                yield dict(lead_id=row["lead_id"], record=row["lead_id"], issue=issue, value=value)


def snapshot(db, today, rules, input_hash):
    payload = json.dumps(rules, sort_keys=True)
    key = (today.isoformat(), rules["version"])
    db.execute("""CREATE TABLE IF NOT EXISTS runs(
        as_of TEXT, version TEXT, settings TEXT, input_hash TEXT, PRIMARY KEY(as_of,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS history(
        as_of TEXT, version TEXT, lead_id TEXT, stage TEXT, team TEXT, priority INTEGER,
        score INTEGER, reason TEXT, PRIMARY KEY(as_of,version,lead_id))""")
    previous = db.execute("SELECT settings FROM runs WHERE version=? LIMIT 1", (rules["version"],)).fetchone()
    if previous and previous[0] != payload:
        raise ValueError("Settings changed. Use a new version.")
    old = db.execute("SELECT settings,input_hash FROM runs WHERE as_of=? AND version=?", key).fetchone()
    if old and tuple(old) != (payload, input_hash):
        raise ValueError("Snapshot already exists with different inputs or settings. Use a new version.")
    db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?,?)", (*key, payload, input_hash))
    if old:
        stored = list(db.execute("SELECT * FROM history WHERE as_of=? AND version=? ORDER BY lead_id", key))
        current = list(db.execute("""SELECT as_of,rule_version,lead_id,stage,team,priority,score,reason
                                     FROM routes ORDER BY lead_id"""))
        if [tuple(r) for r in stored] != [tuple(r) for r in current]:
            raise ValueError("Routing changed. Use a new rule version.")
    db.execute("""INSERT OR IGNORE INTO history
                  SELECT as_of,rule_version,lead_id,stage,team,priority,score,reason FROM routes""")


def run(today, folder=ROOT / "data/raw", out=ROOT / "published", rules=RULES):
    validate_rules(rules)
    with publication(out, today, rules["version"]) as (db, staging, metadata):
        tables, columns, counts, input_hash = extract(folder, today, rules)
        metadata["counts"] = counts
        if not tables["leads"]:
            raise ValueError("No usable leads")
        build(db, tables, columns, counts, today, rules, input_hash, staging)
        expected = {queue_filename(team) for team in TEAMS}
        expected.update({"exceptions.csv", "warnings.csv", "rejects.csv",
                         "analytics.txt", "quality.json", "scoring_comparison.csv", "team_changes.csv"})
        for name in expected:
            if not (staging / name).stat().st_size:
                raise ValueError(f"Empty artifact {name}")
    print(f"Published {staging}")
    return staging


def build(db, tables, columns, counts, today, rules, input_hash, out):
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("BEGIN")
    for name in ["routes", "customer_360", *reversed(tables)]:
        db.execute(f"DROP TABLE IF EXISTS {name}")
    for name, rows in tables.items():
        fields = columns[name]
        definitions = []
        for field in fields:
            if not field.isidentifier():
                raise ValueError(field)
            kind = "INTEGER" if field in ("amount", "company_size", "points", "line") else "TEXT"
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
    params = dict(rules, today=today.isoformat())
    db.execute((ROOT / "sql/customer_360.sql").read_text(), params)
    db.execute("CREATE UNIQUE INDEX person ON customer_360(lead_id)")
    people = db.execute("SELECT * FROM customer_360 ORDER BY lead_id").fetchall()
    decisions = [classify(person, rules) for person in people]
    db.execute("""CREATE TEMP TABLE decisions(lead_id TEXT PRIMARY KEY, stage TEXT, team TEXT,
               priority INTEGER, reason TEXT, next_action TEXT, sql_plus INTEGER)""")
    db.executemany("""INSERT INTO decisions VALUES
        (:lead_id,:stage,:team,:priority,:reason,:next_action,:sql_plus)""", decisions)
    db.execute("""CREATE TABLE routes AS SELECT c.*, stage, team, priority, reason, next_action, sql_plus
                  FROM customer_360 c JOIN decisions USING(lead_id)""")
    db.execute("CREATE UNIQUE INDEX assigned ON routes(lead_id)")
    if len(people) != len(tables["leads"]) or any(d["team"] not in TEAMS for d in decisions):
        raise ValueError("Incomplete assignment")
    for name, count in counts.items():
        loaded = db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        if loaded + count["merged"] + count["rejected"] != count["raw"]:
            raise ValueError(f"Unbalanced {name}")
    if db.execute("SELECT sum(amount) FROM orders").fetchone()[0] != db.execute(
            "SELECT sum(ltv) FROM routes WHERE first_order IS NOT NULL").fetchone()[0]:
        raise ValueError("Revenue reconciliation failed")
    snapshot(db, today, rules, input_hash)
    print(f"routed={len(people)} as_of={today} version={rules['version']}")
    issues = list(quality_issues(db))
    export(out / "warnings.csv", ["lead_id", "record", "issue", "value"], issues)
    profile = dict(as_of=today.isoformat(), version=rules["version"], counts=counts,
                   warnings=Counter(i["issue"] for i in issues),
                   passive_capped=sum(p["passive_raw"] > rules["passive_cap"] for p in people),
                   teams=Counter(d["team"] for d in decisions))
    write_queues(db, out)
    review = sorted(exceptions(tables["rejects"]), key=lambda r: r["priority"])
    export(out / "exceptions.csv", ["priority", "review_owner", "source_id", "source_lead",
           "raw_amount", "reason", "action"], review)
    profile["checks"] = evaluate(db, out, today, rules, counts)
    profile["manual_review"] = Counter(r["review_owner"] for r in review)
    print(f"Verified {len(people)} assignments. Rejected events needing review: {len(review)}")
    (out / "quality.json").write_text(json.dumps(profile, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    export(out / "rejects.csv", columns["rejects"], tables["rejects"])
    write_analytics(db, out)
    scores = list(compare(db, today, rules))
    export(out / "scoring_comparison.csv", list(scores[0]), scores)
    export(out / "team_changes.csv", list(scores[0]), [r for r in scores if r["team_changed"]])


def write_queues(db, out):
    for team in TEAMS:
        result = db.execute("""SELECT lead_id, priority, stage, team, company, first_name, last_name,
                   CASE WHEN stage!='Suppressed' THEN email END email,
                   CASE WHEN stage!='Suppressed' THEN phone END phone,
                   commercial_hold, next_action, reason, relationship, open_tickets, ticket_age,
                   renewal_due, renewal_days, next_expiry, ltv, company_size, largest_deal, next_close,
                   last_activity, last_demo, intent_points, passive_points, score, as_of, rule_version
            FROM routes WHERE team=? ORDER BY priority,
            CASE WHEN team='Service' THEN ticket_age END DESC,
            CASE WHEN team='Renewals' THEN renewal_days END,
            CASE WHEN stage='Opportunity' THEN next_close END,
            CASE WHEN stage='SQL' THEN last_activity END DESC,
            ltv DESC,score DESC,lead_id""", (team,))
        export(out / queue_filename(team),
               [c[0] for c in result.description], map(dict, result))


def write_analytics(db, out):
    sql = (ROOT / "sql/analytics.sql").read_text().split("-- Results")[0]
    with (out / "analytics.txt").open("w", encoding="utf-8", newline="\n") as report:
        for query in sql.strip().rstrip(";").split(";"):
            result = db.execute(query)
            print(" | ".join(c[0] for c in result.description), file=report)
            for row in result:
                print(" | ".join(map(str, row)), file=report)
            print(file=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--rules", type=Path, default=ROOT / "rules.json")
    parser.add_argument("--out", type=Path, default=ROOT / "published")
    args = parser.parse_args()
    run(args.as_of, out=args.out, rules=json.loads(args.rules.read_text(encoding="utf-8-sig")))
