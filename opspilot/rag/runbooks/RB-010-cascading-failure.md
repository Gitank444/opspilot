# Finding the origin of a cascading failure

## Symptoms
Several services alert at once. The service that raised the alert is often only a victim.

## Diagnosis
1. Get the dependency map and start from the alerting service.
2. Follow failing calls downstream until you reach a service whose own dependencies are healthy.
3. That service is the most likely origin. Its logs describe a cause instead of an upstream error.

## Remediation
Fix the origin first. Do not restart or roll back the services that only report upstream errors.

## Verification
Services recover in reverse order, from the origin up to the gateway.
