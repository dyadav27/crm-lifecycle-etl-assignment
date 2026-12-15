# CRM lifecycle ETL

Run from the repository root with Python 3.10+ and its standard library. Tested on Python 3.14. No services, credentials or package installation are needed.

    python -m src.pipeline --as-of 2026-11-16
    python -m unittest discover -s tests -v

The date is required. The supplied extracts are a fixed snapshot, so use the date above to reproduce the submitted results.

The pipeline reads five UTF-8 files in data/raw, prints counts and replaces the current snapshot in output/crm.db (SQLite, generated locally). Open that database in a SQLite client to explore the five cleaned tables, aliases, routes and rejects. The pipeline also executes [the five queries](sql/analytics.sql) and writes [the report](output/analytics.txt).

Each team gets one CSV in output, ordered by priority (1 first), then lifetime spend, engagement and ID. Marketing must exclude Suppressed rows from outreach. [Rejects](output/rejects.csv) include the original row and input line number. The aliases table maps every accepted source ID to its canonical lead.

## Reconciliation

259 lead rows minus 9 invalid emails and 10 merged identities give 240 assignments across nine teams. The 33 rejects include those 9 leads, 14 unmatched children, 6 repeated activity IDs and 4 future activities. Seven customers have contracts due within 30 days ($166,000 lifetime spend). Two need Service first, leaving five in the Renewals queue.

See [routing and scoring](docs/lifecycle_design.md) and [assumptions and operations](docs/decisions.md). All records are synthetic. Keep this repository private.
