# Memory climbs until workers are killed

## Symptoms
Memory usage rises in a steady line and never returns to its baseline. Garbage collection pauses grow, latency climbs with memory, and workers are eventually OOMKilled.

## Diagnosis
1. Plot memory over the full window. A leak is a ramp; a traffic spike is a step that follows request rate.
2. Find when the ramp began and look for a code release shortly before it.
3. In the diff look for caches without eviction, module-level collections, or keys that are unique per request.

## Remediation
Roll back the release that introduced the growth. A restart only buys time: memory starts climbing again immediately.

## Verification
Memory returns to baseline and stays flat for at least 30 minutes.
