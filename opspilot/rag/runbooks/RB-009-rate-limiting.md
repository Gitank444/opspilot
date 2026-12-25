# Unexpected 429 responses at the edge

## Symptoms
Clients receive 429 while backend services are healthy and see less traffic than usual.

## Diagnosis
1. Check whether total request rate is really high. If it is normal, the limit is wrong, not the traffic.
2. Compare the limit printed in the log line with the limit in the last configuration change.

## Remediation
If a configuration change lowered the limit, revert it. If traffic is abusive, keep the limit and block the source.

## Verification
429 responses stop and backend request rates return to normal.
