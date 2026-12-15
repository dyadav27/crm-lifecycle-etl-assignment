# CRM lifecycle ETL

Run from the repository root with Python 3.10+ and its standard library. Tested on Python 3.14. No services, credentials or package installation are needed.

    python -m src.pipeline --as-of 2026-11-16
    python -m unittest discover -s tests -v

The date is required. The supplied extracts are a fixed snapshot, so use the date above to reproduce the submitted results.

The pipeline reads five UTF-8 files in data/raw, prints counts and prints the published folder containing crm.db and all reports. The default is published/runs/<run_id> selected by published/CURRENT.json. The tracked output/ folder contains static examples. To locate the latest generated folder, run the following command.

    python -c "from pathlib import Path; from src.publication import current; print(current(Path('published')))"

Open that database in a SQLite client to explore the five cleaned tables, aliases, routes and rejects. The pipeline also executes [the five queries](sql/analytics.sql) and writes [the report](output/analytics.txt).

Each team gets one CSV per run, ordered by priority (1 first) and team-specific urgency. Marketing must exclude Suppressed rows from outreach. [Rejects](output/rejects.csv) include the original row and input line number. See [profile and trade-offs](docs/profile.md), [quality totals](output/quality.json) and [retained warnings](output/warnings.csv). The aliases table maps every accepted source ID to its canonical lead.

## Reconciliation

259 lead rows minus 9 invalid emails and 10 merged identities give 240 assignments across nine teams. The 33 rejects include those 9 leads, 14 unmatched children, 6 repeated activity IDs and 4 future activities. Seven customers have contracts due within 30 days ($166,000 lifetime spend). Two need Service first, leaving five in the Renewals queue.

See [routing and scoring](docs/lifecycle_design.md) and [assumptions and operations](docs/decisions.md). All records are synthetic. Keep this repository private.

## How to inspect a decision

Python validates the five feeds and maps source IDs. [SQL](sql/customer_360.sql) aggregates each child table separately before joining to leads. This keeps one row per person and prevents duplicate spend. Python applies [ordered rules](src/rules.py), checks row counts and revenue, then produces nine queues. The queues are internal work lists, never automatic send lists.

For example, open [Service](output/service.csv) and find L0175. The customer needs help now, with a renewal in 12 days. Trace the assignment in SQLite with the following queries.

```sql
SELECT * FROM customer_360 WHERE lead_id='L0175';
SELECT * FROM tickets WHERE lead_id='L0175';
SELECT * FROM history WHERE lead_id='L0175' ORDER BY as_of,version;
```

## Compare rule versions

Copy [rules.json](rules.json) to trial.json, change version to "trial" and sql to 70. Use a separate output folder for experiments. The second run copies the prior experiment database and retains both versions in history. Open crm.db in the folder printed by the second command.

    python -m src.pipeline --as-of 2026-11-16 --out scratch
    python -m src.pipeline --as-of 2026-11-16 --out scratch --rules trial.json

```sql
SELECT version,stage,count(*) FROM history WHERE as_of='2026-11-16'
GROUP BY version,stage ORDER BY version,stage;
```

Use a new version for changes to settings, routing logic or corrected inputs for an existing date. Real historical movements require daily extracts. Running the single sample against earlier dates cannot reconstruct past CRM statuses.

See [run acceptance checks and business metrics](docs/evaluation.md) and [urgent or financial exceptions](output/exceptions.csv) before using the team lists.

[Scoring comparison and five business scenarios](docs/scoring.md) explains the optional recency model. Each run produces scoring_comparison.csv and team_changes.csv alongside the unchanged baseline queues.


## Operating a run

Read CURRENT.json once per job and use its run_id for all reads. See [publication and recovery](docs/decisions.md#nightly-operation). The output root passed to --out is a snapshot collection. Existing flat folders from earlier releases are independent archives and are not imported automatically.

Validate policy changes by running the tests and using a separate --out folder. Each policy entry maps a stage to an owner and action. Sales selects the enterprise or inside team using the configured thresholds. Service, renewal and suppression ownership are protected. Precedence remains explicit in select_stage. Bump version when changing configuration or routing logic.
