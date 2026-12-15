# Decisions and production plan

## Identity and data quality

Trim and lowercase email, then require a basic address shape. All nine failures also lack usable phones. Keep the earliest created record per email (lowest ID breaks ties) to preserve acquisition source. Fill missing phone, size, country and owner from subsequent records. Status has no update timestamp, so the earliest record wins unless any duplicate is Disqualified, which triggers a commercial hold. Shared inboxes could merge unrelated people. Before production, confirm the identity key and reconcile conflicting opt-outs conservatively.

Map observed countries to two-letter codes. Keep explicit international prefixes. Add +1 only to unprefixed ten-digit numbers on US records. Retain phone_raw and withhold ambiguous numbers from queues. Unknown countries, short phones and missing sizes become null. The phone convention follows the sample formats and needs validation before dialing. Keep raw files for audit. First valid ID wins within each file. Reject missing parents, invalid event dates and future events, while permitting future contract ends and expected deal closes. Preserve valid child events even when they predate lead capture, since imports can lag.

## Metrics

Assume whole USD. Lifetime value here is historical order revenue, with no margin or future revenue estimate. Count each qualifying customer once even with multiple contracts. Use earliest active expiry for renewal exposure regardless of queue. Open high-severity tickets include Pending and Escalated, and only purchasers enter the customer ranking.

For source quality, divide customers plus non-disqualified prospects with an open opportunity, Qualified status or qualifying score by all unique leads from that source. Count each person once regardless of service precedence. Closed Won alone does not prove payment. Paid Search leads at 23/34 versus Trade Show at 20/30. The gap is too small to justify reallocating spend on this sample alone.

## Nightly operation

The job holds a SQLite writer lock on the publication root. It backs up the last successful database into a fresh run directory, rebuilds tables and exports reports there. It checks report presence, CRM reconciliation, database integrity and foreign keys before replacing CURRENT.json on the same local filesystem. Consumers must resolve the manifest once and keep using that directory. This provides atomic visibility on filesystems supporting atomic replacement. It does not guarantee durability across a power loss.

CURRENT.json records the run ID, predecessor, UTC start and end, code and input SHA-256 hashes, rule version, dataset counts and published status. The code hash covers Python and SQL sources. Prior manifests are archived as <run_id>.json in the publication root. On a caught build or switch error the job records failed.json in the unpublished run directory. A hard stop can leave an unreferenced folder. Never select a run by directory timestamp. Invalid configuration fails before a run starts. Retain published directories until readers finish. Purging old or abandoned folders is a separate operational task.

In production, schedule after all five extracts arrive, verify headers and freshness, then run in an isolated dated folder. Check raw = loaded + merged + rejected per file, foreign keys, unique assignments and queue totals. Alert on missing inputs, empty lead sets, reconciliation failures or unexpected changes in reject rates and team volumes. Compare against the preceding week. Publish the folder by switching a pointer only after checks pass. Keep the last good run available and retry from immutable inputs.

The runs table stores dated input hashes and rule settings. History preserves assignments by date, version and canonical ID. Reuse the same publication root for subsequent days. A rule version cannot be reused with different settings even on another date. Archive source extracts and code commits separately in production. For a threshold change from 60 to 70, test 59/60/69/70, compare both versions on the same snapshot, review queue shifts and activate the new version prospectively. Retain prior snapshots. Label any historical simulation separately.

With more time I would add automatic retention, consent integration and validation of scoring weights against subsequent deal outcomes. Full refresh keeps late corrections and date-based transitions simple at this volume.
