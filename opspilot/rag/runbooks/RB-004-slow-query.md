# Slow database queries and missing indexes

## Symptoms
Latency jumps while CPU and memory of the service look normal. Logs show slow query warnings with `Seq Scan` and a very large number of examined rows.

## Diagnosis
1. Take the query from the slow query log and note its filter and sort columns.
2. Check migrations for a dropped or renamed index on those columns.
3. If there was no migration, check table growth. A query can cross the point where a full scan becomes slow without any release.

## Remediation
Create the missing index (`add_index`) or roll back the migration that dropped it. Create indexes concurrently in production.

## Verification
The slow query warnings stop and p95 latency returns to baseline.
