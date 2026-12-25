# Errors right after a code release

## Symptoms
A service starts throwing a new exception within a few minutes of its own code release. Upstream callers show 5xx errors that are only a consequence.

## Diagnosis
1. Find the service whose logs contain the original exception, not the ones reporting `upstream` failures.
2. List deployments and compare the release time with the first occurrence of the exception.
3. Read the diff. Confirm that the changed lines can produce that exact exception.
4. Rule out harmless releases: text, documentation, cache headers and dependency patch bumps rarely cause a new exception type.

## Remediation
Roll back the release (`rollback_deployment`). Rolling forward is slower and riskier during an incident.

## Verification
The exception count falls to zero within five minutes, followed by the error rate of upstream callers.
