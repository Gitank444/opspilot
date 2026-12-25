# Traffic surge and saturated capacity

## Symptoms
Request rate rises to several times its normal level, CPU approaches 100% and queues fill. Errors are rejections or timeouts, not exceptions.

## Diagnosis
1. Compare request rate with its baseline. In a surge it rises before latency does.
2. Identify the source: a campaign, a crawler or a retry storm.
3. Check that no release explains the extra load.

## Remediation
Scale the saturated service (`scale_service`). For abusive traffic, tighten the rate limit instead.

## Verification
CPU falls below 70% and queue depth returns to zero while request rate is still high.
