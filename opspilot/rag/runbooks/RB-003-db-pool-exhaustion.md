# Database connection pool exhausted

## Symptoms
Requests fail with `QueuePool limit reached` or `connection timed out`. The connection count is flat at the pool maximum while database CPU is normal.

## Diagnosis
1. Query `db_connections` and compare it with the pool size of the service.
2. Decide between a leak and real demand. If request rate is flat while connections climb, connections are being leaked.
3. Look for warnings about connections held for a long time and note the endpoint.
4. Read recent diffs for code paths that acquire a connection and return or raise before releasing it.

## Remediation
For a leak, roll back the release that introduced it. Increase the pool (`increase_db_pool`) only when demand has really grown, because a larger pool just delays a leak.

## Verification
Connections fall back to the normal level and pool timeouts stop.
