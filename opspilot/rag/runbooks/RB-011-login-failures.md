# Login and token failures

## Symptoms
Login success rate drops. Either auth is overloaded, or it cannot sign or verify tokens.

## Diagnosis
1. Compare latency and error rate of auth. Fast failures suggest a credential or certificate problem. Slow failures suggest overload.
2. Search auth logs for `signing`, `certificate` and `queue full`.

## Remediation
Rotate the signing certificate for credential failures. Scale auth for overload.

## Verification
Login success rate returns above 99%.
