# Expired API key, certificate or token

## Symptoms
A call that worked yesterday fails on every attempt with 401, 403 or a certificate error. Latency often drops because requests fail fast. The failure starts at a sharp point in time with no related release.

## Diagnosis
1. Search logs for `401`, `expired`, `certificate` and `notAfter`.
2. Look for earlier expiry warnings and for a renewal job that did not run.
3. Confirm that no release touched the credential.

## Remediation
Rotate the credential (`rotate_credential`) in the service that owns it. Restarting or rolling back does not help, because the old credential stays expired.

## Verification
Authentication errors stop at once after rotation. Add an expiry alert 30 days ahead.
