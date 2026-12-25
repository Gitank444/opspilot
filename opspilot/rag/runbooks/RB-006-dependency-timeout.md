# External dependency is slow or down

## Symptoms
One service has high latency close to its timeout value, low CPU, and log lines that name an external provider. Callers inherit the same latency.

## Diagnosis
1. Get the dependency map and separate internal services from external providers.
2. Check that the service itself is idle: low CPU and normal memory mean it is waiting.
3. Confirm that the timeout messages name the external provider and that no recent release changed the client.

## Remediation
Enable the circuit breaker (`enable_circuit_breaker`) so calls fail fast or use the fallback provider. Contact the provider.

## Verification
Latency drops as soon as the breaker opens. Error rate settles once the fallback takes traffic.
