# Configuration change broke a service

## Symptoms
Behaviour changes suddenly after a configuration release, with no code change. Typical signs are wrong hostnames, wrong limits, or missing environment variables.

## Diagnosis
1. List deployments and look at entries of kind `config`.
2. Read the diff and compare old and new values. Look for lost zeros, staging hosts and swapped units.
3. Match the changed value with the text of the error, for example the hostname or the limit it reports.

## Remediation
Revert the configuration change (`revert_config`) using its deployment ID.

## Verification
The error message that contained the wrong value disappears.
